"""沙箱执行服务。

使用 Docker SDK 在隔离容器中执行用户代码与测试，
支持失败测试复现、补丁应用与验证、依赖安装等场景。
所有容器均以非 root 用户运行、禁用网络（依赖安装除外），
并施加 CPU/内存/时间限制，确保执行安全可控。
"""
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import docker
from docker.errors import APIError, DockerException, ImageNotFound

from app.core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class SandboxResult:
    """沙箱执行结果。"""

    # 运行类型：baseline / failing_test / patched_test / regression / install_deps / apply_patch
    run_type: str
    # 运行状态：success / failed / error / timeout
    status: str
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duration_ms: Optional[int] = None


class SandboxService:
    """沙箱执行服务：管理 Docker 容器的创建、运行与清理。"""

    def __init__(self) -> None:
        # Docker 客户端懒加载，避免导入时即连接
        self._client: Optional[docker.DockerClient] = None

    # ---------------- 客户端管理 ----------------

    def _get_client(self) -> docker.DockerClient:
        """懒加载 Docker 客户端，缓存复用。

        若 Docker 未安装或未运行，抛出 RuntimeError 并给出友好提示。
        """
        if self._client is not None:
            return self._client
        try:
            self._client = docker.from_env()
        except DockerException as exc:
            raise RuntimeError(
                f"无法连接 Docker 守护进程，请确认 Docker 已安装并运行: {exc}"
            ) from exc
        return self._client

    # ---------------- 镜像选择 ----------------

    def _image_for_language(self, language: str) -> str:
        """根据编程语言返回对应的沙箱镜像名。"""
        lang = (language or "").lower()
        if lang in ("javascript", "js", "typescript", "ts"):
            return "repropilot/sandbox-node:latest"
        if lang == "python":
            return "repropilot/sandbox-python:latest"
        raise ValueError(f"不支持的编程语言: {language}")

    # ---------------- 核心容器执行 ----------------

    def _run_container(
        self,
        image: str,
        workspace: Path,
        command: list[str],
        timeout: int,
        run_type: str = "unknown",
        network_mode: str = "none",
    ) -> SandboxResult:
        """创建并运行容器，收集结果后强制清理。

        - 将 workspace 挂载到容器 /workspace
        - 以非 root 用户 repropilot 运行
        - 限制 CPU/内存，默认禁用网络
        - 超时则 kill 并标记 timeout
        - 无论成功失败均强制 remove 容器
        """
        # 获取 workspace 绝对路径，用于卷挂载
        workspace_abs = str(workspace.resolve())
        volumes = {workspace_abs: {"bind": "/workspace", "mode": "rw"}}

        # CPU 配额：period 默认 100000 微秒，quota = cpu_limit * 100000
        cpu_quota = settings.SANDBOX_CPU_LIMIT * 100000
        mem_limit = f"{settings.SANDBOX_MEM_LIMIT_MB}m"

        started_at = datetime.now()
        container = None

        # 先确保客户端可用，避免在创建容器时才报错
        try:
            client = self._get_client()
        except RuntimeError as exc:
            return SandboxResult(
                run_type=run_type,
                status="error",
                stderr=str(exc),
            )

        try:
            container = client.containers.create(
                image=image,
                command=command,
                volumes=volumes,
                working_dir="/workspace",
                user="repropilot",
                mem_limit=mem_limit,
                cpu_quota=cpu_quota,
                network_mode=network_mode,
                detach=True,
            )
            container.start()

            # 等待容器结束，超时则 kill
            exit_code: Optional[int] = None
            status = "error"
            try:
                # container.wait 在超时时会抛出 ReadTimeout / APIError 等异常
                result = container.wait(timeout=timeout)
                exit_code = result.get("StatusCode")
                status = "success" if exit_code == 0 else "failed"
            except Exception as wait_exc:
                # 超时或连接异常：尝试 kill 容器并标记为 timeout
                logger.warning("容器等待异常（可能超时）: %s", wait_exc)
                try:
                    container.kill()
                except Exception:
                    pass
                status = "timeout"

            # 收集日志（stdout/stderr 分离：demux=True 返回元组）
            stdout = ""
            stderr = ""
            try:
                stdout_bytes, stderr_bytes = container.logs(
                    stdout=True, stderr=True, demux=True
                )
                if stdout_bytes:
                    stdout = stdout_bytes.decode("utf-8", errors="replace")
                if stderr_bytes:
                    stderr = stderr_bytes.decode("utf-8", errors="replace")
            except Exception as log_exc:
                stderr += f"\n[日志收集失败: {log_exc}]"

            finished_at = datetime.now()
            duration_ms = int((finished_at - started_at).total_seconds() * 1000)

            return SandboxResult(
                run_type=run_type,
                status=status,
                exit_code=exit_code,
                stdout=stdout,
                stderr=stderr,
                duration_ms=duration_ms,
            )
        except ImageNotFound:
            return SandboxResult(
                run_type=run_type,
                status="error",
                stderr=(
                    f"沙箱镜像 {image} 未找到，请先在 sandbox/ 目录下构建沙箱镜像: "
                    f"docker build -t {image} sandbox/<lang>/"
                ),
            )
        except Exception as exc:
            logger.exception("沙箱容器执行异常")
            return SandboxResult(
                run_type=run_type,
                status="error",
                stderr=f"沙箱执行异常: {exc}",
            )
        finally:
            # 确保容器被清理，避免泄漏
            if container is not None:
                try:
                    container.remove(force=True)
                except Exception:
                    pass

    # ---------------- 数据库记录 ----------------

    def _record_run(
        self,
        db_session,
        task_id: int,
        result: SandboxResult,
    ) -> None:
        """将沙箱执行结果写入 SandboxRun 表。

        若提供 db_session 则复用，否则新建 session 并在写入后关闭。
        """
        from app.core.database import SessionLocal
        from app.models.task import SandboxRun

        finished_at = datetime.now()
        started_at = finished_at - timedelta(milliseconds=result.duration_ms or 0)

        run = SandboxRun(
            task_id=task_id,
            run_type=result.run_type,
            status=result.status,
            exit_code=result.exit_code,
            stdout=result.stdout,
            stderr=result.stderr,
            duration_ms=result.duration_ms,
            started_at=started_at,
            finished_at=finished_at,
        )

        if db_session is not None:
            db_session.add(run)
            db_session.commit()
        else:
            session = SessionLocal()
            try:
                session.add(run)
                session.commit()
            finally:
                session.close()

    # ---------------- 失败测试 ----------------

    def run_failing_test(
        self,
        task_id: int,
        workspace: Path,
        test_file: str,
        test_command: str,
        language: str,
        db_session=None,
    ) -> SandboxResult:
        """运行失败测试（修复前，预期失败）。

        test_file 为 workspace 内的相对路径，应已存在于 workspace 中。
        test_command 为在容器内执行的测试命令（如 npx jest / pytest）。
        """
        try:
            image = self._image_for_language(language)
        except ValueError as exc:
            result = SandboxResult(
                run_type="failing_test",
                status="error",
                stderr=str(exc),
            )
            self._record_run(db_session, task_id, result)
            return result

        # test_file 为 workspace 内相对路径，确保文件存在（若不存在仅记录警告）
        if test_file:
            test_path = workspace / test_file
            if not test_path.exists():
                logger.warning("测试文件不存在: %s", test_path)

        # 用 sh -c 执行测试命令，支持管道与复合命令
        command = ["sh", "-c", test_command]
        result = self._run_container(
            image=image,
            workspace=workspace,
            command=command,
            timeout=settings.SANDBOX_TIMEOUT_SEC,
            run_type="failing_test",
        )
        self._record_run(db_session, task_id, result)
        return result

    # ---------------- 补丁应用与验证 ----------------

    def apply_patch_and_validate(
        self,
        task_id: int,
        workspace: Path,
        patch_diff: str,
        test_file: str,
        test_command: str,
        language: str,
        run_regression: bool = True,
        db_session=None,
    ) -> dict:
        """应用补丁并验证。

        步骤：
        1. 将 patch_diff 写入 workspace/patch.diff
        2. 在容器内执行 git apply（失败则 fallback 到 patch -p1）
        3. 运行修复后的测试（预期通过）
        4. （可选）运行回归测试

        返回 dict：{apply_result, patched_test_result, regression_result}
        """
        # 步骤1：将补丁写入 workspace/patch.diff
        patch_path = workspace / "patch.diff"
        try:
            patch_path.write_text(patch_diff, encoding="utf-8")
        except Exception as exc:
            apply_result = SandboxResult(
                run_type="apply_patch",
                status="error",
                stderr=f"写入补丁文件失败: {exc}",
            )
            self._record_run(db_session, task_id, apply_result)
            return {
                "apply_result": apply_result,
                "patched_test_result": None,
                "regression_result": None,
            }

        # 获取镜像
        try:
            image = self._image_for_language(language)
        except ValueError as exc:
            apply_result = SandboxResult(
                run_type="apply_patch",
                status="error",
                stderr=str(exc),
            )
            self._record_run(db_session, task_id, apply_result)
            return {
                "apply_result": apply_result,
                "patched_test_result": None,
                "regression_result": None,
            }

        # 步骤2：在容器内执行 git apply（失败则尝试 patch -p1 作为 fallback）
        apply_command = ["sh", "-c", "git apply patch.diff"]
        apply_result = self._run_container(
            image=image,
            workspace=workspace,
            command=apply_command,
            timeout=settings.SANDBOX_TIMEOUT_SEC,
            run_type="apply_patch",
        )
        if apply_result.status != "success":
            # fallback: patch -p1 < patch.diff
            fallback_command = ["sh", "-c", "patch -p1 < patch.diff"]
            apply_result = self._run_container(
                image=image,
                workspace=workspace,
                command=fallback_command,
                timeout=settings.SANDBOX_TIMEOUT_SEC,
                run_type="apply_patch",
            )
        self._record_run(db_session, task_id, apply_result)

        # 若补丁应用失败，直接返回，不继续测试
        if apply_result.status != "success":
            return {
                "apply_result": apply_result,
                "patched_test_result": None,
                "regression_result": None,
            }

        # 步骤3：运行修复后的测试（预期通过）
        command = ["sh", "-c", test_command]
        patched_test_result = self._run_container(
            image=image,
            workspace=workspace,
            command=command,
            timeout=settings.SANDBOX_TIMEOUT_SEC,
            run_type="patched_test",
        )
        self._record_run(db_session, task_id, patched_test_result)

        # 步骤4（可选）：运行回归测试
        regression_result = None
        if run_regression:
            # 根据语言确定回归测试命令
            lang = (language or "").lower()
            if lang in ("javascript", "js", "typescript", "ts"):
                regression_command = "npm test"
            elif lang == "python":
                regression_command = "pytest"
            else:
                regression_command = "npm test"

            command = ["sh", "-c", regression_command]
            regression_result = self._run_container(
                image=image,
                workspace=workspace,
                command=command,
                timeout=settings.SANDBOX_TIMEOUT_SEC,
                run_type="regression",
            )
            self._record_run(db_session, task_id, regression_result)

        return {
            "apply_result": apply_result,
            "patched_test_result": patched_test_result,
            "regression_result": regression_result,
        }

    # ---------------- 依赖安装 ----------------

    def install_dependencies(
        self,
        task_id: int,
        workspace: Path,
        language: str,
        db_session=None,
    ) -> SandboxResult:
        """在沙箱内安装项目依赖。

        依赖安装需要网络访问，因此使用 bridge 网络模式（而非 none）。
        - javascript/typescript：执行 npm install
        - python：执行 pip install -r requirements.txt（若存在）
        """
        try:
            image = self._image_for_language(language)
        except ValueError as exc:
            result = SandboxResult(
                run_type="install_deps",
                status="error",
                stderr=str(exc),
            )
            self._record_run(db_session, task_id, result)
            return result

        lang = (language or "").lower()
        if lang in ("javascript", "js", "typescript", "ts"):
            command = ["sh", "-c", "npm install"]
        elif lang == "python":
            # 仅当存在 requirements.txt 时安装
            command = [
                "sh",
                "-c",
                "if [ -f requirements.txt ]; then pip install -r requirements.txt; fi",
            ]
        else:
            result = SandboxResult(
                run_type="install_deps",
                status="error",
                stderr=f"不支持的语言: {language}",
            )
            self._record_run(db_session, task_id, result)
            return result

        # 依赖安装需要网络，使用 bridge 网络模式
        result = self._run_container(
            image=image,
            workspace=workspace,
            command=command,
            timeout=settings.SANDBOX_TIMEOUT_SEC,
            run_type="install_deps",
            network_mode="bridge",
        )
        self._record_run(db_session, task_id, result)
        return result

    # ---------------- 清理 ----------------

    def cleanup(self) -> None:
        """清理所有 repropilot 沙箱相关的停止容器（可选维护操作）。"""
        try:
            client = self._get_client()
        except RuntimeError:
            return

        try:
            containers = client.containers.list(all=True)
            for container in containers:
                try:
                    # 仅清理 repropilot 沙箱镜像相关的停止容器
                    image_tags = container.image.tags or []
                    is_sandbox = any(
                        tag.startswith("repropilot/sandbox-") for tag in image_tags
                    )
                    if is_sandbox and container.status != "running":
                        container.remove(force=True)
                        logger.info("已清理停止的沙箱容器: %s", container.id)
                except Exception:
                    pass
        except Exception:
            logger.exception("清理沙箱容器失败")
