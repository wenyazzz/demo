"""任务相关 Pydantic 模型与状态机常量。

定义任务状态机常量、任务创建/更新/响应的 Pydantic 模型，
以及沙箱运行、AI 调用等响应模型。
"""
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, Field


# 任务状态机常量
class TaskStatus:
    """任务状态枚举值。"""

    CREATED = "created"
    INGESTING = "ingesting"
    ANALYZING = "analyzing"
    REPRODUCING = "reproducing"
    TESTING_GENERATING = "testing_generating"
    PATCH_GENERATING = "patch_generating"
    SANDBOX_VALIDATING = "sandbox_validating"
    REPORTING = "reporting"
    DONE = "done"
    FAILED = "failed"

    # 全部状态值列表
    ALL = [
        CREATED,
        INGESTING,
        ANALYZING,
        REPRODUCING,
        TESTING_GENERATING,
        PATCH_GENERATING,
        SANDBOX_VALIDATING,
        REPORTING,
        DONE,
        FAILED,
    ]


class TaskCreate(BaseModel):
    """任务创建请求模型（JSON 形式）。"""

    title: Optional[str] = Field(default=None, max_length=255, description="任务标题")
    description: str = Field(..., min_length=1, max_length=10000, description="问题描述")
    log_snippet: Optional[str] = Field(default=None, max_length=20000, description="日志片段")
    ingest_type: str = Field(default="snippet", description="接入类型：zip / git / snippet")
    ingest_ref: Optional[str] = Field(default=None, max_length=512, description="接入引用")
    language: Optional[str] = Field(default=None, max_length=20, description="编程语言")
    test_framework: Optional[str] = Field(default=None, max_length=20, description="测试框架")
    ai_provider: Optional[str] = Field(default=None, max_length=40, description="AI 服务商")


class TaskUpdate(BaseModel):
    """任务更新请求模型。"""

    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[str] = None
    progress: Optional[int] = None
    error_msg: Optional[str] = None
    ai_provider: Optional[str] = None
    ai_model: Optional[str] = None


class TaskOut(BaseModel):
    """任务响应模型。"""

    id: int
    title: str
    description: str
    log_snippet: Optional[str] = None
    ingest_type: str
    ingest_ref: Optional[str] = None
    language: Optional[str] = None
    test_framework: Optional[str] = None
    ai_provider: Optional[str] = None
    ai_model: Optional[str] = None
    status: str
    progress: int
    error_msg: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TaskArtifactOut(BaseModel):
    """任务产物响应模型。"""

    id: int
    task_id: int
    stage: str
    kind: str
    content: str
    created_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class SandboxRunOut(BaseModel):
    """沙箱运行记录响应模型。"""

    id: int
    task_id: int
    run_type: str
    status: str
    exit_code: Optional[int] = None
    stdout: Optional[str] = None
    stderr: Optional[str] = None
    duration_ms: Optional[int] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TaskResultOut(BaseModel):
    """任务结果响应模型（M1 占位）。"""

    task_id: int
    status: str
    progress: int
    artifacts: List[TaskArtifactOut] = Field(default_factory=list, description="产物列表")


class SettingOut(BaseModel):
    """配置项响应模型。"""

    key: str
    value: str
    updated_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class SettingUpdate(BaseModel):
    """配置项更新请求模型。"""

    value: str = Field(..., description="配置值")
