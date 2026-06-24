"""ORM 模型定义。

包含 Task、TaskArtifact、SandboxRun、AICall、Setting 五张表，
字段严格按数据模型设计文档定义，并建立必要索引。
"""
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

# SQLite 不支持 BIGINT 自增主键，需用 INTEGER PRIMARY KEY；
# MySQL 使用 BIGINT。通过 with_variant 按方言切换类型。
BigIntPK = BigInteger().with_variant(Integer, "sqlite")
BigIntFK = BigInteger().with_variant(Integer, "sqlite")


class Task(Base):
    """任务表：记录一次 Bug 修复任务的完整信息。"""

    __tablename__ = "tasks"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False, comment="任务标题")
    description: Mapped[str] = mapped_column(Text, nullable=False, comment="任务描述")
    log_snippet: Mapped[str | None] = mapped_column(Text, nullable=True, comment="日志片段")
    ingest_type: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="接入类型：log/file/git/snippet"
    )
    ingest_ref: Mapped[str | None] = mapped_column(
        String(512), nullable=True, comment="接入引用：git_url / 文件名等"
    )
    language: Mapped[str | None] = mapped_column(String(20), nullable=True, comment="编程语言")
    test_framework: Mapped[str | None] = mapped_column(
        String(20), nullable=True, comment="测试框架"
    )
    ai_provider: Mapped[str | None] = mapped_column(String(40), nullable=True, comment="AI 服务商")
    ai_model: Mapped[str | None] = mapped_column(String(60), nullable=True, comment="AI 模型名")
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="created", comment="任务状态"
    )
    progress: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="进度 0-100")
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True, comment="错误信息")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="更新时间",
    )

    # 关联关系
    artifacts: Mapped[list["TaskArtifact"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    sandbox_runs: Mapped[list["SandboxRun"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )
    ai_calls: Mapped[list["AICall"]] = relationship(
        back_populates="task", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_status", "status"),
        Index("idx_created_at", "created_at"),
    )


class TaskArtifact(Base):
    """任务产物表：存储各阶段生成的产物（如复现脚本、补丁、报告等）。"""

    __tablename__ = "task_artifacts"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        BigIntFK, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, comment="任务 ID"
    )
    stage: Mapped[str] = mapped_column(String(30), nullable=False, comment="产物所属阶段")
    kind: Mapped[str] = mapped_column(String(30), nullable=False, comment="产物类型")
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="产物内容")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )

    task: Mapped["Task"] = relationship(back_populates="artifacts")

    __table_args__ = (
        Index("idx_task_id", "task_id"),
        Index("idx_task_stage", "task_id", "stage"),
    )


class SandboxRun(Base):
    """沙箱执行记录表：记录每次沙箱运行的结果。"""

    __tablename__ = "sandbox_runs"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        BigIntFK, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, comment="任务 ID"
    )
    run_type: Mapped[str] = mapped_column(String(20), nullable=False, comment="运行类型")
    status: Mapped[str] = mapped_column(String(20), nullable=False, comment="运行状态")
    exit_code: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="退出码")
    stdout: Mapped[str | None] = mapped_column(Text, nullable=True, comment="标准输出")
    stderr: Mapped[str | None] = mapped_column(Text, nullable=True, comment="标准错误")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="耗时（毫秒）")
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="开始时间")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, comment="结束时间")

    task: Mapped["Task"] = relationship(back_populates="sandbox_runs")

    __table_args__ = (Index("idx_task_id", "task_id"),)


class AICall(Base):
    """AI 调用记录表：记录每次 AI 接口调用的元信息。"""

    __tablename__ = "ai_calls"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    task_id: Mapped[int] = mapped_column(
        BigIntFK, ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False, comment="任务 ID"
    )
    stage: Mapped[str] = mapped_column(String(30), nullable=False, comment="调用所属阶段")
    provider: Mapped[str] = mapped_column(String(40), nullable=False, comment="AI 服务商")
    model: Mapped[str] = mapped_column(String(60), nullable=False, comment="模型名")
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="提示词 token 数")
    completion_tokens: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="补全 token 数"
    )
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True, comment="耗时（毫秒）")
    success: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0, comment="是否成功 0/1")
    error_msg: Mapped[str | None] = mapped_column(Text, nullable=True, comment="错误信息")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now(), comment="创建时间"
    )

    task: Mapped["Task"] = relationship(back_populates="ai_calls")

    __table_args__ = (Index("idx_task_id", "task_id"),)


class Setting(Base):
    """系统配置表：键值对存储可动态修改的配置。"""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True, comment="配置键")
    value: Mapped[str] = mapped_column(Text, nullable=False, comment="配置值")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
        comment="更新时间",
    )
