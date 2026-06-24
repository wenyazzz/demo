"""代码接入服务子包。

导出 IngestService 单例 ingest_service，供任务处理流程调用。
"""
from app.services.ingest.detector import ProjectInfo, detect_project, summarize_structure
from app.services.ingest.service import IngestResult, IngestService
from app.services.ingest.workspace import (
    cleanup_workspace,
    create_workspace,
    get_workspace,
    get_workspace_root,
)

# 全局服务单例
ingest_service = IngestService()

__all__ = [
    "ingest_service",
    "IngestService",
    "IngestResult",
    "ProjectInfo",
    "detect_project",
    "summarize_structure",
    "get_workspace_root",
    "create_workspace",
    "get_workspace",
    "cleanup_workspace",
]
