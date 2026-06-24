"""任务进度推送管理器。

管理 WebSocket 订阅者，在后台流水线执行过程中向已连接的客户端
实时推送阶段变更与进度事件。

由于流水线在后台线程中同步执行，而 WebSocket 发送是异步操作，
这里通过 asyncio.run_coroutine_threadsafe 桥接到事件循环。
"""
import asyncio
import logging
from typing import Any, Optional

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ProgressManager:
    """任务进度推送管理器（进程内单例）。"""

    def __init__(self) -> None:
        # task_id -> 订阅该任务的 WebSocket 集合
        self._subscribers: dict[int, set[WebSocket]] = {}
        # 主事件循环引用，在首个 WebSocket 连接时捕获
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """记录主事件循环，供后台线程跨线程推送使用。"""
        self._loop = loop

    async def subscribe(self, task_id: int, websocket: WebSocket) -> None:
        """订阅指定任务的进度推送。调用前需已 websocket.accept()。"""
        if task_id not in self._subscribers:
            self._subscribers[task_id] = set()
        self._subscribers[task_id].add(websocket)
        logger.info("WebSocket 订阅任务 %s，当前订阅数 %d", task_id, len(self._subscribers[task_id]))

    def unsubscribe(self, task_id: int, websocket: WebSocket) -> None:
        """取消订阅。"""
        subs = self._subscribers.get(task_id)
        if subs and websocket in subs:
            subs.discard(websocket)
            if not subs:
                del self._subscribers[task_id]
            logger.info("WebSocket 取消订阅任务 %s", task_id)

    def publish(self, task_id: int, event: dict[str, Any]) -> None:
        """向指定任务的所有订阅者推送事件。

        在后台线程中调用：通过 run_coroutine_threadsafe 把发送操作
        投递到主事件循环执行。若事件循环不可用或无订阅者则静默跳过。
        """
        subs = self._subscribers.get(task_id)
        if not subs:
            return
        if self._loop is None:
            return

        # 复制订阅者列表，避免发送过程中集合变动
        targets = list(subs)
        payload = event

        async def _broadcast() -> None:
            dead: list[WebSocket] = []
            for ws in targets:
                try:
                    await ws.send_json(payload)
                except Exception:
                    # 连接已断开，标记为待清理
                    dead.append(ws)
            for ws in dead:
                self.unsubscribe(task_id, ws)

        try:
            asyncio.run_coroutine_threadsafe(_broadcast(), self._loop)
        except RuntimeError:
            # 事件循环已关闭等异常，忽略
            pass


# 全局单例
progress_manager = ProgressManager()
