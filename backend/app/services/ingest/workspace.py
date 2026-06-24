"""工作区目录管理模块。

负责为每个任务创建独立的工作区目录，并保证路径安全：
- 工作区根目录默认为后端服务运行目录下的 "workspace" 子目录，
  可通过环境变量 WORKSPACE_ROOT 覆盖（相对路径基于服务运行目录解析）。
- 禁止任务工作区路径逃逸（防止 ../ 注入攻击）。
"""
import shutil
from pathlib import Path

from app.core.config import settings
from app.core.exceptions import BadRequestError


def _resolve_workspace_root() -> Path:
    """解析工作区根目录的绝对路径。

    若 settings.WORKSPACE_ROOT 为相对路径，则基于当前工作目录解析；
    否则直接使用绝对路径。
    """
    root = Path(settings.WORKSPACE_ROOT)
    if not root.is_absolute():
        # 相对路径基于服务运行目录（cwd）解析
        root = Path.cwd() / root
    return root.resolve()


def get_workspace_root() -> Path:
    """返回工作区根目录，不存在则创建。"""
    root = _resolve_workspace_root()
    root.mkdir(parents=True, exist_ok=True)
    return root


def _validate_task_id(task_id: int) -> None:
    """校验 task_id 合法性，防止路径注入。"""
    if not isinstance(task_id, int) or task_id <= 0:
        raise BadRequestError(f"非法的任务 ID: {task_id}")


def _safe_join(root: Path, *parts: str) -> Path:
    """安全拼接路径，确保结果仍在 root 之下，防止路径逃逸。"""
    # 拒绝包含 .. 的成分
    for part in parts:
        if ".." in Path(part).parts:
            raise BadRequestError(f"路径包含非法字符 '..': {part}")
    target = (root / Path(*parts)).resolve()
    # 校验 target 仍在 root 之下（或等于 root）
    try:
        target.relative_to(root.resolve())
    except ValueError:
        raise BadRequestError(f"路径逃逸出工作区根目录: {target}")
    return target


def create_workspace(task_id: int) -> Path:
    """为任务创建独立工作区目录 workspace/{task_id}，返回路径。

    若目录已存在则直接返回，避免覆盖已有内容。
    """
    _validate_task_id(task_id)
    root = get_workspace_root()
    workspace = _safe_join(root, str(task_id))
    workspace.mkdir(parents=True, exist_ok=True)
    return workspace


def get_workspace(task_id: int) -> Path:
    """获取任务工作区路径（不创建）。

    若不存在则抛出 BadRequestError。
    """
    _validate_task_id(task_id)
    root = get_workspace_root()
    workspace = _safe_join(root, str(task_id))
    if not workspace.exists():
        raise BadRequestError(f"任务 {task_id} 的工作区不存在")
    return workspace


def cleanup_workspace(task_id: int) -> None:
    """删除任务工作区（任务结束时调用）。

    不存在则静默忽略。
    """
    _validate_task_id(task_id)
    root = get_workspace_root()
    workspace = _safe_join(root, str(task_id))
    if not workspace.exists():
        return
    # 递归删除目录树
    shutil.rmtree(workspace, ignore_errors=True)
