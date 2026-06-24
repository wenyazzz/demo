"""任务服务层。

实现任务的 CRUD 与相关查询逻辑，并触发修复闭环流水线。
"""
import logging
import threading
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.models.task import SandboxRun, Setting, Task, TaskArtifact
from app.schemas.task import TaskCreate, TaskUpdate

logger = logging.getLogger(__name__)


class TaskService:
    """任务服务：封装任务相关的数据库操作。"""

    # ---------------- 任务 CRUD ----------------

    def create_task(self, db: Session, payload: TaskCreate) -> Task:
        """创建任务记录。

        M1 阶段仅创建记录返回 task_id，不做实际处理。
        """
        # 若未提供标题，则用描述前若干字符作为标题
        title = payload.title or (payload.description[:50] if payload.description else "未命名任务")
        task = Task(
            title=title,
            description=payload.description,
            log_snippet=payload.log_snippet,
            ingest_type=payload.ingest_type,
            ingest_ref=payload.ingest_ref,
            language=payload.language,
            test_framework=payload.test_framework,
            ai_provider=payload.ai_provider,
            status="created",
            progress=0,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task

    def get_task(self, db: Session, task_id: int) -> Task:
        """根据 ID 查询任务，不存在则抛出 NotFoundError。"""
        task = db.get(Task, task_id)
        if task is None:
            raise NotFoundError(f"任务 {task_id} 不存在")
        return task

    def update_task(self, db: Session, task_id: int, payload: TaskUpdate) -> Task:
        """更新任务字段。"""
        task = self.get_task(db, task_id)
        update_data = payload.model_dump(exclude_unset=True)
        for field, value in update_data.items():
            setattr(task, field, value)
        db.commit()
        db.refresh(task)
        return task

    def delete_task(self, db: Session, task_id: int) -> None:
        """删除任务（级联删除关联产物与运行记录）。"""
        task = self.get_task(db, task_id)
        db.delete(task)
        db.commit()

    def list_tasks(
        self,
        db: Session,
        status: Optional[str] = None,
        page: int = 1,
        size: int = 20,
    ) -> tuple[list[Task], int]:
        """分页查询任务列表，可按状态过滤。

        返回 (任务列表, 总数)。
        """
        stmt = select(Task)
        if status:
            stmt = stmt.where(Task.status == status)
        # 总数
        from sqlalchemy import func

        count_stmt = select(func.count()).select_from(stmt.subquery())
        total = db.execute(count_stmt).scalar_one()
        # 分页
        offset = (page - 1) * size
        stmt = stmt.order_by(Task.created_at.desc()).offset(offset).limit(size)
        tasks = list(db.execute(stmt).scalars().all())
        return tasks, total

    # ---------------- 任务产物 ----------------

    def list_artifacts(self, db: Session, task_id: int) -> list[TaskArtifact]:
        """查询任务的所有产物。"""
        # 先校验任务存在
        self.get_task(db, task_id)
        stmt = select(TaskArtifact).where(TaskArtifact.task_id == task_id)
        return list(db.execute(stmt).scalars().all())

    # ---------------- 沙箱运行日志 ----------------

    def list_sandbox_runs(self, db: Session, task_id: int) -> list[SandboxRun]:
        """查询任务的沙箱执行日志列表。"""
        self.get_task(db, task_id)
        stmt = select(SandboxRun).where(SandboxRun.task_id == task_id)
        return list(db.execute(stmt).scalars().all())

    # ---------------- 配置管理 ----------------

    def get_setting(self, db: Session, key: str) -> Optional[Setting]:
        """读取单个配置项。"""
        return db.get(Setting, key)

    def list_settings(self, db: Session) -> list[Setting]:
        """读取全部配置项。"""
        stmt = select(Setting).order_by(Setting.key)
        return list(db.execute(stmt).scalars().all())

    def upsert_setting(self, db: Session, key: str, value: str) -> Setting:
        """新增或更新配置项。"""
        setting = db.get(Setting, key)
        if setting is None:
            setting = Setting(key=key, value=value)
            db.add(setting)
        else:
            setting.value = value
        db.commit()
        db.refresh(setting)
        return setting

    # ---------------- 流水线触发 ----------------

    def trigger_pipeline(self, task_id: int) -> None:
        """在后台线程中触发任务修复闭环流水线。

        立即返回不阻塞调用方，流水线在守护线程中执行，
        通过 ProgressManager 向 WebSocket 推送进度。
        """
        from app.services.task.pipeline import task_pipeline

        thread = threading.Thread(
            target=self._run_pipeline_safely,
            args=(task_id,),
            daemon=True,
            name=f"repropilot-task-{task_id}",
        )
        thread.start()
        logger.info("任务 %s 流水线已触发（线程 %s）", task_id, thread.name)

    @staticmethod
    def _run_pipeline_safely(task_id: int) -> None:
        """安全执行流水线，捕获所有异常防止线程静默退出。"""
        from app.services.task.pipeline import task_pipeline

        try:
            task_pipeline.run(task_id)
        except Exception:
            logger.exception("任务 %s 流水线线程异常", task_id)

    def get_report(self, db: Session, task_id: int) -> str:
        """获取任务的 Markdown 报告。

        优先返回 AI 生成的报告产物，若无则返回占位报告。
        """
        task = self.get_task(db, task_id)
        stmt = (
            select(TaskArtifact)
            .where(TaskArtifact.task_id == task_id, TaskArtifact.stage == "report")
            .order_by(TaskArtifact.created_at.desc())
        )
        artifact = db.execute(stmt).scalars().first()
        if artifact and artifact.content:
            return artifact.content
        # 兜底占位报告
        return (
            f"# ReproPilot 任务报告\n\n"
            f"- **任务 ID**: {task.id}\n"
            f"- **标题**: {task.title}\n"
            f"- **状态**: {task.status}\n"
            f"- **进度**: {task.progress}%\n\n"
            f"> 报告尚未生成或任务未完成。\n"
        )


# 全局服务单例
task_service = TaskService()
