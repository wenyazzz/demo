"""AI 提供商抽象基类与公共数据结构。

定义所有 AI 提供商需要遵循的统一接口，以及调用过程中传递的
消息与结果数据结构。各具体提供商在 providers 子包中实现。
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class ChatMessage:
    """聊天消息。"""

    role: str  # "system" / "user" / "assistant"
    content: str


@dataclass
class ChatResult:
    """AI 调用返回结果。"""

    content: str
    prompt_tokens: Optional[int] = None
    completion_tokens: Optional[int] = None
    latency_ms: Optional[int] = None
    model: str = ""


class AIProvider(ABC):
    """AI 提供商抽象基类。

    所有具体提供商需实现 chat 方法，对外提供统一的同步调用接口。
    """

    name: str = ""  # 提供商标识
    default_model: str = ""  # 默认模型

    @abstractmethod
    def chat(
        self,
        messages: list[ChatMessage],
        model: str = "",
        temperature: float = 0.2,
        timeout: int = 120,
    ) -> ChatResult:
        """同步调用聊天接口。

        Args:
            messages: 消息列表。
            model: 模型名，为空时使用 default_model。
            temperature: 采样温度。
            timeout: 超时时间（秒）。

        Returns:
            ChatResult 调用结果。

        Raises:
            ValueError: API key 未配置。
            RuntimeError: HTTP 调用失败。
        """
        ...
