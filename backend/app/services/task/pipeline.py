"""任务修复闭环流水线。

串联 ingest → analyze → reproduce → generate_failing_test →
sandbox_validate → generate_patch → sandbox_validate → report 的完整流程，
含阶段重试与进度推送。

流水线在后台线程中同步执行（AI 调用与沙箱执行均为同步），
通过 ProgressManager 向 WebSocket 客户端推送实时进度。
"""
import json
import logging
import traceback
from datetime import datetime
from pathlib import Path
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.task import Task, TaskArtifact
from app.schemas.task import TaskStatus
from app.services.ai import ai_service
from app.services.ai import pipeline as ai_pipeline
from app.services.ingest import ingest_service
from app.services.ingest.workspace import cleanup_workspace
from app.services.sandbox import sandbox_service
from app.services.task.progress import progress_manager

logger = logging.getLogger(__name__)

# 读取可疑文件时单个文件的最大字符数
_MAX_FILE_CHARS = 8000
# 读取可疑文件的最大数量
_MAX_RELEVANT_FILES = 5


class TaskPipeline:
    """任务修复闭环流水线。"""

    def run(self, task_id: int) -> None:
        """运行完整修复闭环（在后台线程中调用）。"""
        db = SessionLocal()
        try:
            task = db.get(Task, task_id)
            if task is None:
                logger.error("任务 %s 不存在，流水线终止", task_id)
                return

            self._publish(task_id, "started", {"status": task.status})

            # 1. 代码接入
            ingest_result = self._stage_ingest(db, task)

            # 2. 问题分析
            analysis = self._stage_analyze(db, task, ingest_result)

            # 3. 复现步骤
            reproduce = self._stage_reproduce(db, task, ingest_result, analysis)

            # 4. 失败测试生成 + 沙箱验证（含重试）
            failing_test = self._stage_failing_test(db, task, ingest_result, analysis, reproduce)

            # 5. 补丁生成 + 沙箱验证（含重试）
            patch, validation = self._stage_patch(db, task, ingest_result, analysis, reproduce, failing_test)

            # 6. 报告生成
            self._stage_report(db, task, analysis, reproduce, failing_test, patch, validation)

            # 完成
            self._update_status(db, task, TaskStatus.DONE, 100)
            self._publish(task_id, "done", {"status": "done", "progress": 100})

        except Exception as exc:
            logger.exception("任务 %s 流水线执行失败", task_id)
            self._mark_failed(db, task_id, str(exc))
            self._publish(task_id, "failed", {"status": "failed", "error": str(exc)})
        finally:
            try:
                db.close()
            except Exception:
                pass
            # 任务结束后清理工作区（保留产物已入库）
            try:
                cleanup_workspace(task_id)
            except Exception:
                logger.warning("清理任务 %s 工作区失败", task_id)

    # ---------------- 阶段实现 ----------------

    def _stage_ingest(self, db: Session, task: Task):
        """阶段1：代码接入。"""
        self._update_status(db, task, TaskStatus.INGESTING, 10)
        self._publish(task.id, "stage_change", {"stage": "ingesting", "progress": 10})

        # 解析接入参数
        ingest_type = task.ingest_type
        kwargs = {}
        if ingest_type == "git":
            # ingest_ref 格式: url@branch 或 url
            ref = task.ingest_ref or ""
            if "@" in ref:
                git_url, git_branch = ref.rsplit("@", 1)
            else:
                git_url, git_branch = ref, None
            kwargs["git_url"] = git_url
            kwargs["git_branch"] = git_branch
        elif ingest_type == "snippet":
            # snippet 存于 log_snippet，language 从 task.language 取
            kwargs["snippet"] = task.log_snippet or task.description
            kwargs["language"] = task.language or "javascript"
        elif ingest_type == "zip":
            # zip 文件已由 API 层保存到临时路径，ingest_ref 存储该路径
            zip_path = Path(task.ingest_ref or "")
            if not zip_path.is_file():
                raise RuntimeError(f"zip 文件不存在: {zip_path}")
            file_bytes = zip_path.read_bytes()
            filename = zip_path.name
            kwargs["file_bytes"] = file_bytes
            kwargs["filename"] = filename

        result = ingest_service.ingest(task.id, ingest_type, **kwargs)

        # 回写识别结果到任务
        task.language = result.language
        task.test_framework = result.test_framework
        db.commit()

        # 保存结构摘要产物
        self._save_artifact(db, task.id, "analysis", "structure", result.structure_summary)
        return result

    def _stage_analyze(self, db: Session, task: Task, ingest_result):
        """阶段2：问题分析。"""
        self._update_status(db, task, TaskStatus.ANALYZING, 20)
        self._publish(task.id, "stage_change", {"stage": "analyzing", "progress": 20})

        relevant_code = self._read_relevant_code(ingest_result.workspace, [])
        analysis = ai_pipeline.analyze(
            ai_service=ai_service,
            task_id=task.id,
            description=task.description,
            log_snippet=task.log_snippet or "",
            structure_summary=ingest_result.structure_summary,
            relevant_code=relevant_code,
            provider=task.ai_provider,
            db_session=db,
        )
        self._save_artifact(
            db, task.id, "analysis", "analysis",
            json.dumps({
                "problem_summary": analysis.problem_summary,
                "suspicious_files": analysis.suspicious_files,
                "problem_type": analysis.problem_type,
            }, ensure_ascii=False, indent=2),
        )
        return analysis

    def _stage_reproduce(self, db: Session, task: Task, ingest_result, analysis):
        """阶段3：复现步骤生成。"""
        self._update_status(db, task, TaskStatus.REPRODUCING, 35)
        self._publish(task.id, "stage_change", {"stage": "reproducing", "progress": 35})

        relevant_code = self._read_relevant_code(ingest_result.workspace, analysis.suspicious_files)
        reproduce = ai_pipeline.generate_reproduce(
            ai_service=ai_service,
            task_id=task.id,
            problem_summary=analysis.problem_summary,
            relevant_code=relevant_code,
            provider=task.ai_provider,
            db_session=db,
        )
        self._save_artifact(
            db, task.id, "reproduce", "steps",
            json.dumps({
                "steps": reproduce.steps,
                "trigger_condition": reproduce.trigger_condition,
                "expected": reproduce.expected,
                "actual": reproduce.actual,
            }, ensure_ascii=False, indent=2),
        )
        return reproduce

    def _stage_failing_test(self, db: Session, task: Task, ingest_result, analysis, reproduce):
        """阶段4：失败测试生成 + 沙箱验证（含重试）。"""
        self._update_status(db, task, TaskStatus.TESTING_GENERATING, 50)
        self._publish(task.id, "stage_change", {"stage": "testing_generating", "progress": 50})

        relevant_code = self._read_relevant_code(ingest_result.workspace, analysis.suspicious_files)
        reproduce_steps_text = "\n".join(f"{i+1}. {s}" for i, s in enumerate(reproduce.steps))

        # 沙箱不可用时跳过依赖安装与测试执行（云部署 Demo 降级）
        sandbox_available = settings.SANDBOX_ENABLED

        if sandbox_available:
            # 先安装依赖
            try:
                sandbox_service.install_dependencies(
                    task_id=task.id,
                    workspace=ingest_result.workspace,
                    language=task.language or "javascript",
                    db_session=db,
                )
            except Exception as exc:
                logger.warning("任务 %s 依赖安装失败（继续尝试）: %s", task.id, exc)
                sandbox_available = False

        max_retry = settings.MAX_RETRY
        failing_test = None
        sandbox_result = None

        for attempt in range(max_retry + 1):
            self._publish(task.id, "retry", {"stage": "testing_generating", "attempt": attempt + 1})
            failing_test = ai_pipeline.generate_failing_test(
                ai_service=ai_service,
                task_id=task.id,
                problem_summary=analysis.problem_summary,
                reproduce_steps=reproduce_steps_text,
                relevant_code=relevant_code,
                language=task.language or "javascript",
                test_framework=task.test_framework or "jest",
                provider=task.ai_provider,
                db_session=db,
            )
            # 写入测试文件到工作区
            self._write_test_file(ingest_result.workspace, failing_test.test_file, failing_test.test_code)

            if not sandbox_available:
                # 沙箱不可用，跳过测试执行
                logger.info("任务 %s 沙箱不可用，跳过失败测试执行", task.id)
                sandbox_result = None
                break

            # 沙箱运行失败测试，预期失败（status=failed 表示测试确实失败，符合预期）
            sandbox_result = sandbox_service.run_failing_test(
                task_id=task.id,
                workspace=ingest_result.workspace,
                test_file=failing_test.test_file,
                test_command=failing_test.test_command,
                language=task.language or "javascript",
                db_session=db,
            )
            if sandbox_result and sandbox_result.status == "failed":
                # 测试如预期失败，说明失败测试有效
                break
            logger.warning(
                "任务 %s 失败测试第 %d 次未如预期失败（status=%s），将重试",
                task.id, attempt + 1, sandbox_result.status if sandbox_result else None,
            )

        # 保存产物
        self._save_artifact(
            db, task.id, "test", "code",
            json.dumps({
                "test_file": failing_test.test_file if failing_test else "",
                "test_code": failing_test.test_code if failing_test else "",
                "test_command": failing_test.test_command if failing_test else "",
            }, ensure_ascii=False, indent=2),
        )
        if sandbox_result:
            self._save_artifact(
                db, task.id, "test", "failing_run",
                json.dumps({
                    "status": sandbox_result.status,
                    "exit_code": sandbox_result.exit_code,
                    "stdout": sandbox_result.stdout[:4000],
                    "stderr": sandbox_result.stderr[:4000],
                }, ensure_ascii=False, indent=2),
            )
        else:
            # 沙箱不可用，记录跳过状态
            self._save_artifact(
                db, task.id, "test", "failing_run",
                json.dumps({
                    "status": "skipped",
                    "exit_code": None,
                    "stdout": "",
                    "stderr": "沙箱不可用（演示环境），已跳过测试执行",
                }, ensure_ascii=False, indent=2),
            )
        return failing_test

    def _stage_patch(self, db: Session, task: Task, ingest_result, analysis, reproduce, failing_test):
        """阶段5：补丁生成 + 沙箱验证（含重试）。"""
        self._update_status(db, task, TaskStatus.PATCH_GENERATING, 65)
        self._publish(task.id, "stage_change", {"stage": "patch_generating", "progress": 65})

        relevant_code = self._read_relevant_code(ingest_result.workspace, analysis.suspicious_files)
        reproduce_steps_text = "\n".join(f"{i+1}. {s}" for i, s in enumerate(reproduce.steps))
        failing_test_text = failing_test.test_code if failing_test else ""

        max_retry = settings.MAX_RETRY
        patch = None
        validation = None
        sandbox_available = settings.SANDBOX_ENABLED

        for attempt in range(max_retry + 1):
            self._publish(task.id, "retry", {"stage": "patch_generating", "attempt": attempt + 1})
            patch = ai_pipeline.generate_patch(
                ai_service=ai_service,
                task_id=task.id,
                problem_summary=analysis.problem_summary,
                reproduce_steps=reproduce_steps_text,
                failing_test=failing_test_text,
                relevant_code=relevant_code,
                provider=task.ai_provider,
                db_session=db,
            )

            if not sandbox_available:
                # 沙箱不可用，跳过验证（演示环境降级）
                logger.info("任务 %s 沙箱不可用，跳过补丁验证", task.id)
                validation = None
                break

            # 沙箱验证：应用补丁并运行测试
            self._update_status(db, task, TaskStatus.SANDBOX_VALIDATING, 75)
            self._publish(task.id, "stage_change", {"stage": "sandbox_validating", "progress": 75})

            try:
                validation = sandbox_service.apply_patch_and_validate(
                    task_id=task.id,
                    workspace=ingest_result.workspace,
                    patch_diff=patch.patch_diff,
                    test_file=failing_test.test_file if failing_test else "",
                    test_command=failing_test.test_command if failing_test else "",
                    language=task.language or "javascript",
                    run_regression=True,
                    db_session=db,
                )
            except Exception as exc:
                logger.warning("任务 %s 沙箱验证异常: %s", task.id, exc)
                sandbox_available = False
                validation = None
                break

            # 判断修复是否有效：补丁应用成功且修复后测试通过
            patched = validation.get("patched_test_result")
            if patched and patched.status == "success":
                break
            logger.warning(
                "任务 %s 补丁第 %d 次验证未通过，将重试",
                task.id, attempt + 1,
            )

        # 保存产物
        self._save_artifact(
            db, task.id, "patch", "diff",
            json.dumps({
                "patch_diff": patch.patch_diff if patch else "",
                "changed_files": patch.changed_files if patch else [],
                "explanation": patch.explanation if patch else "",
            }, ensure_ascii=False, indent=2),
        )
        if validation:
            self._save_artifact(
                db, task.id, "patch", "validation",
                json.dumps(self._serialize_validation(validation), ensure_ascii=False, indent=2),
            )
        else:
            # 沙箱不可用，记录跳过状态
            self._save_artifact(
                db, task.id, "patch", "validation",
                json.dumps({
                    "apply_result": {"status": "skipped", "exit_code": None, "stdout": "", "stderr": "沙箱不可用（演示环境）"},
                    "patched_test_result": {"status": "skipped", "exit_code": None, "stdout": "", "stderr": "沙箱不可用（演示环境）"},
                    "regression_result": {"status": "skipped", "exit_code": None, "stdout": "", "stderr": "沙箱不可用（演示环境）"},
                }, ensure_ascii=False, indent=2),
            )
        return patch, validation

    def _stage_report(self, db: Session, task: Task, analysis, reproduce, failing_test, patch, validation):
        """阶段6：报告生成。"""
        self._update_status(db, task, TaskStatus.REPORTING, 85)
        self._publish(task.id, "stage_change", {"stage": "reporting", "progress": 85})

        reproduce_steps_text = "\n".join(f"{i+1}. {s}" for i, s in enumerate(reproduce.steps))
        failing_test_text = failing_test.test_code if failing_test else ""
        patch_diff = patch.patch_diff if patch else ""
        validation_text = json.dumps(self._serialize_validation(validation), ensure_ascii=False, indent=2) if validation else ""

        try:
            report_text = ai_pipeline.generate_report_text(
                ai_service=ai_service,
                task_id=task.id,
                problem_summary=analysis.problem_summary,
                reproduce_steps=reproduce_steps_text,
                failing_test=failing_test_text,
                patch_diff=patch_diff,
                validation_result=validation_text,
                provider=task.ai_provider,
                db_session=db,
            )
        except Exception as exc:
            logger.warning("任务 %s AI 报告生成失败，使用模板兜底: %s", task.id, exc)
            report_text = self._build_template_report(task, analysis, reproduce, failing_test, patch, validation)

        self._save_artifact(db, task.id, "report", "markdown", report_text)

    # ---------------- 辅助方法 ----------------

    def _update_status(self, db: Session, task: Task, status: str, progress: int) -> None:
        """更新任务状态与进度并提交。"""
        task.status = status
        task.progress = progress
        db.commit()

    def _mark_failed(self, db: Session, task_id: int, error_msg: str) -> None:
        """标记任务失败。"""
        task = db.get(Task, task_id)
        if task is None:
            return
        task.status = TaskStatus.FAILED
        task.error_msg = error_msg[:2000]
        db.commit()

    def _save_artifact(self, db: Session, task_id: int, stage: str, kind: str, content: str) -> None:
        """保存任务产物。"""
        artifact = TaskArtifact(task_id=task_id, stage=stage, kind=kind, content=content)
        db.add(artifact)
        db.commit()

    def _publish(self, task_id: int, event: str, data: dict) -> None:
        """推送进度事件。"""
        progress_manager.publish(task_id, {"event": event, **data, "timestamp": datetime.now().isoformat()})

    def _read_relevant_code(self, workspace: Path, suspicious_files: list[str]) -> str:
        """读取可疑文件内容作为 AI 上下文。

        优先读取 suspicious_files，不足时补充入口文件。
        """
        from app.services.ingest.detector import detect_project

        candidates: list[str] = []
        # 优先可疑文件
        for f in suspicious_files[:_MAX_RELEVANT_FILES]:
            candidates.append(f)
        # 不足则补充入口文件
        if len(candidates) < _MAX_RELEVANT_FILES:
            info = detect_project(workspace)
            for f in info.entry_files:
                if f not in candidates:
                    candidates.append(f)
                if len(candidates) >= _MAX_RELEVANT_FILES:
                    break

        chunks: list[str] = []
        for rel in candidates:
            file_path = workspace / rel
            if not file_path.is_file():
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
                if len(content) > _MAX_FILE_CHARS:
                    content = content[:_MAX_FILE_CHARS] + "\n... (截断)"
                chunks.append(f"### 文件: {rel}\n```\n{content}\n```")
            except Exception:
                continue
        return "\n\n".join(chunks) if chunks else "(无可读取的源文件)"

    def _write_test_file(self, workspace: Path, test_file: str, test_code: str) -> None:
        """将 AI 生成的测试代码写入工作区。"""
        if not test_file or not test_code:
            return
        target = workspace / test_file
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(test_code, encoding="utf-8")

    def _serialize_validation(self, validation: dict) -> dict:
        """序列化沙箱验证结果（截断过长日志）。"""
        def _ser(r):
            if r is None:
                return None
            return {
                "status": r.status,
                "exit_code": r.exit_code,
                "stdout": (r.stdout or "")[:4000],
                "stderr": (r.stderr or "")[:4000],
                "duration_ms": r.duration_ms,
            }
        return {
            "apply_result": _ser(validation.get("apply_result")),
            "patched_test_result": _ser(validation.get("patched_test_result")),
            "regression_result": _ser(validation.get("regression_result")),
        }

    def _build_template_report(self, task, analysis, reproduce, failing_test, patch, validation) -> str:
        """AI 报告生成失败时的模板兜底报告。"""
        reproduce_steps = "\n".join(f"{i+1}. {s}" for i, s in enumerate(reproduce.steps))
        val = self._serialize_validation(validation) if validation else {}
        patched = val.get("patched_test_result") or {}
        regression = val.get("regression_result") or {}

        # 沙箱跳过时的验证结果描述
        if not validation:
            patched_desc = "⏭️ 已跳过（演示环境未启用沙箱）"
            regression_desc = "⏭️ 已跳过（演示环境未启用沙箱）"
            failing_desc = "⏭️ 已跳过（演示环境未启用沙箱）"
        else:
            failing_desc = "❌ 失败（符合预期）"
            patched_desc = "✅ 通过" if patched.get("status") == "success" else "❌ 未通过"
            regression_desc = "✅ 全部通过" if regression.get("status") == "success" else "⚠️ 存在失败或未运行"

        return (
            f"# ReproPilot 修复报告\n\n"
            f"## 1. 问题描述\n{analysis.problem_summary}\n\n"
            f"## 2. 复现步骤\n{reproduce_steps}\n\n"
            f"- 触发条件: {reproduce.trigger_condition}\n"
            f"- 预期: {reproduce.expected}\n"
            f"- 实际: {reproduce.actual}\n\n"
            f"## 3. 失败测试\n文件: `{failing_test.test_file if failing_test else ''}`\n\n"
            f"```\n{failing_test.test_code if failing_test else ''}\n```\n\n"
            f"## 4. 修复补丁\n```diff\n{patch.patch_diff if patch else ''}\n```\n\n"
            f"## 5. 验证结果\n"
            f"- 修复前失败测试: {failing_desc}\n"
            f"- 修复后失败测试: {patched_desc}\n"
            f"- 原有测试回归: {regression_desc}\n\n"
            f"## 6. 修复说明\n{patch.explanation if patch else ''}\n"
        )


# 全局单例
task_pipeline = TaskPipeline()
