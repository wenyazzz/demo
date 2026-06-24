"""任务相关 API 路由。

包含任务 CRUD、结果查询、报告、沙箱日志、WebSocket 进度推送，
以及系统配置管理接口。
"""
import asyncio
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.schemas.common import PageData, ResponseWrapper, success
from app.schemas.task import (
    SandboxRunOut,
    SettingOut,
    SettingUpdate,
    TaskArtifactOut,
    TaskCreate,
    TaskOut,
    TaskResultOut,
    TaskStatus,
    TaskUpdate,
)
from app.services.task.progress import progress_manager
from app.services.task.service import task_service

# 任务路由（前缀 /api/tasks）
router = APIRouter(prefix="/api/tasks", tags=["任务管理"])

# 系统配置路由（前缀 /api/settings）
settings_router = APIRouter(prefix="/api/settings", tags=["系统配置"])

# AI 提供商路由（前缀 /api/providers）
providers_router = APIRouter(prefix="/api/providers", tags=["AI 提供商"])

# WebSocket 路由（前缀 /ws）
ws_router = APIRouter(tags=["WebSocket"])


# ---------------- 任务 CRUD ----------------

@router.post("", response_model=ResponseWrapper[TaskOut], summary="创建任务")
async def create_task(
    request: Request,
    db: Session = Depends(get_db),
):
    """创建任务并触发修复闭环流水线。

    支持 multipart/form-data 与 application/json 两种提交方式。
    创建任务记录后立即返回 task_id，流水线在后台线程异步执行。
    """
    content_type = request.headers.get("content-type", "")
    file_bytes: Optional[bytes] = None
    filename: Optional[str] = None

    if "application/json" in content_type:
        # JSON 提交（仅支持 git / snippet，不支持 zip 文件）
        data = await request.json()
        payload = TaskCreate(**data)
    else:
        # multipart/form-data 提交
        form = await request.form()
        file: Optional[UploadFile] = form.get("file")  # type: ignore
        git_url = form.get("git_url")
        git_branch = form.get("git_branch")
        ingest_type = form.get("ingest_type", "snippet")
        ingest_ref = None

        if ingest_type == "git" and git_url:
            ref = str(git_url)
            if git_branch:
                ref = f"{ref}@{git_branch}"
            ingest_ref = ref
        elif ingest_type == "zip" and file is not None:
            # 读取文件字节，稍后保存到临时路径
            file_bytes = await file.read()
            filename = file.filename or "upload.zip"
            # 文件大小校验
            max_bytes = settings.MAX_UPLOAD_SIZE_MB * 1024 * 1024
            if len(file_bytes) > max_bytes:
                from app.core.exceptions import BadRequestError
                raise BadRequestError(
                    f"文件大小超过上限 {settings.MAX_UPLOAD_SIZE_MB}MB"
                )
            ingest_ref = None  # 保存后回填
        elif ingest_type == "snippet":
            snippet = form.get("snippet")
            if snippet:
                ingest_ref = None

        description = form.get("description") or ""
        snippet = form.get("snippet")
        log_snippet = form.get("log_snippet")
        # snippet 作为代码片段存入 log_snippet 供流水线读取
        if snippet and not log_snippet:
            log_snippet = str(snippet)

        payload = TaskCreate(
            title=form.get("title"),
            description=str(description),
            log_snippet=str(log_snippet) if log_snippet else None,
            ingest_type=str(ingest_type),
            ingest_ref=ingest_ref,
            language=form.get("language"),
            test_framework=form.get("test_framework"),
            ai_provider=form.get("ai_provider"),
        )

    # 创建任务记录
    task = task_service.create_task(db, payload)

    # zip 文件保存到临时路径，路径回填到 ingest_ref
    if file_bytes is not None and filename:
        from app.services.ingest.workspace import get_workspace_root
        uploads_dir = get_workspace_root() / "_uploads"
        uploads_dir.mkdir(parents=True, exist_ok=True)
        zip_path = uploads_dir / f"{task.id}_{filename}"
        zip_path.write_bytes(file_bytes)
        task.ingest_ref = str(zip_path)
        db.commit()
        db.refresh(task)

    # 触发后台流水线
    task_service.trigger_pipeline(task.id)

    return success(TaskOut.model_validate(task).model_dump(mode="json"), message="任务创建成功，已开始处理")


@router.get("", response_model=ResponseWrapper[PageData[TaskOut]], summary="分页查询任务列表")
def list_tasks(
    status: Optional[str] = Query(default=None, description="任务状态过滤"),
    page: int = Query(default=1, ge=1, description="页码"),
    size: int = Query(default=20, ge=1, le=100, description="每页大小"),
    db: Session = Depends(get_db),
):
    """分页查询任务列表，可按状态过滤。"""
    tasks, total = task_service.list_tasks(db, status=status, page=page, size=size)
    items = [TaskOut.model_validate(t).model_dump(mode="json") for t in tasks]
    page_data = PageData[TaskOut](items=items, total=total, page=page, size=size)
    return success(page_data.model_dump(mode="json"))


@router.get("/{task_id}", response_model=ResponseWrapper[TaskOut], summary="查询单个任务")
def get_task(task_id: int, db: Session = Depends(get_db)):
    """查询单个任务的状态与阶段信息。"""
    task = task_service.get_task(db, task_id)
    return success(TaskOut.model_validate(task).model_dump(mode="json"))


@router.put("/{task_id}", response_model=ResponseWrapper[TaskOut], summary="更新任务")
def update_task(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)):
    """更新任务字段。"""
    task = task_service.update_task(db, task_id, payload)
    return success(TaskOut.model_validate(task).model_dump(mode="json"))


@router.delete("/{task_id}", response_model=ResponseWrapper, summary="删除任务")
def delete_task(task_id: int, db: Session = Depends(get_db)):
    """删除任务及其关联产物与运行记录。"""
    task_service.delete_task(db, task_id)
    return success(None, message="任务删除成功")


# ---------------- 任务结果与报告 ----------------

@router.get("/{task_id}/result", response_model=ResponseWrapper[TaskResultOut], summary="获取任务结果")
def get_task_result(task_id: int, db: Session = Depends(get_db)):
    """获取任务结果（M1 返回产物列表占位）。"""
    task = task_service.get_task(db, task_id)
    artifacts = task_service.list_artifacts(db, task_id)
    artifact_list = [TaskArtifactOut.model_validate(a).model_dump(mode="json") for a in artifacts]
    result = TaskResultOut(
        task_id=task.id,
        status=task.status,
        progress=task.progress,
        artifacts=artifact_list,
    )
    return success(result.model_dump(mode="json"))


@router.get("/{task_id}/report", summary="获取 Markdown 报告")
def get_task_report(task_id: int, db: Session = Depends(get_db)):
    """返回任务的 Markdown 报告。

    Content-Type: text/markdown
    优先返回 AI 生成的报告产物，无则返回占位报告。
    """
    markdown = task_service.get_report(db, task_id)
    return Response(content=markdown, media_type="text/markdown")


# ---------------- 沙箱执行日志 ----------------

@router.get(
    "/{task_id}/runs",
    response_model=ResponseWrapper[list[SandboxRunOut]],
    summary="沙箱执行日志列表",
)
def list_sandbox_runs(task_id: int, db: Session = Depends(get_db)):
    """查询任务的沙箱执行日志列表。"""
    runs = task_service.list_sandbox_runs(db, task_id)
    items = [SandboxRunOut.model_validate(r).model_dump(mode="json") for r in runs]
    return success(items)


# ---------------- WebSocket 进度推送 ----------------

@ws_router.websocket("/ws/tasks/{task_id}")
async def task_progress_ws(websocket: WebSocket, task_id: int):
    """任务进度推送 WebSocket。

    连接后订阅指定任务的进度事件，实时推送阶段变更与进度更新。
    """
    await websocket.accept()
    # 捕获主事件循环，供后台线程跨线程推送
    progress_manager.set_loop(asyncio.get_running_loop())
    await progress_manager.subscribe(task_id, websocket)

    # 发送当前任务状态作为初始消息
    db = next(get_db())
    try:
        task = task_service.get_task(db, task_id)
        await websocket.send_json({
            "event": "hello",
            "task_id": task_id,
            "status": task.status,
            "progress": task.progress,
        })
    except Exception:
        await websocket.send_json({"event": "hello", "task_id": task_id})
    finally:
        db.close()

    try:
        # 保持连接，接收客户端心跳
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        progress_manager.unsubscribe(task_id, websocket)


# ---------------- 系统配置管理 ----------------

@settings_router.get("", response_model=ResponseWrapper[list[SettingOut]], summary="读取全部配置")
def list_settings(db: Session = Depends(get_db)):
    """读取全部系统配置项。"""
    settings = task_service.list_settings(db)
    items = [SettingOut.model_validate(s).model_dump(mode="json") for s in settings]
    return success(items)


@settings_router.put("/{key}", response_model=ResponseWrapper[SettingOut], summary="更新配置项")
def update_setting(key: str, payload: SettingUpdate, db: Session = Depends(get_db)):
    """新增或更新指定配置项。"""
    setting = task_service.upsert_setting(db, key, payload.value)
    return success(SettingOut.model_validate(setting).model_dump(mode="json"), message="配置更新成功")


# ---------------- AI 提供商 ----------------

@providers_router.get("", response_model=ResponseWrapper, summary="获取可用 AI 提供商列表")
def list_providers():
    """返回可用 AI 提供商列表及其配置状态。"""
    from app.services.ai import ai_service
    providers = ai_service.list_providers()
    return success(providers)
