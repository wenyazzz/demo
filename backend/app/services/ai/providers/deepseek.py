"""DeepSeek 提供商实现。

DeepSeek 提供 OpenAI 兼容的 chat/completions 接口，
请求与响应字段与 OpenAI 保持一致。
"""
import time

import httpx

from app.core.config import settings
from app.services.ai.base import AIProvider, ChatMessage, ChatResult


class DeepSeekProvider(AIProvider):
    """DeepSeek 提供商。"""

    name = "deepseek"
    default_model = "deepseek-chat"
    api_base = "https://api.deepseek.com/v1/chat/completions"

    def chat(
        self,
        messages: list[ChatMessage],
        model: str = "",
        temperature: float = 0.2,
        timeout: int = 120,
    ) -> ChatResult:
        """调用 DeepSeek 聊天接口。"""
        api_key = settings.DEEPSEEK_API_KEY
        if not api_key:
            raise ValueError("DeepSeek API key 未配置")

        used_model = model or self.default_model
        payload = {
            "model": used_model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": temperature,
        }
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }

        start = time.time()
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(self.api_base, json=payload, headers=headers)
                resp.raise_for_status()
        except httpx.HTTPError as e:
            raise RuntimeError(f"DeepSeek 调用失败: {e}") from e

        latency_ms = int((time.time() - start) * 1000)
        data = resp.json()

        content = data["choices"][0]["message"]["content"]
        usage = data.get("usage", {}) or {}
        return ChatResult(
            content=content,
            prompt_tokens=usage.get("prompt_tokens"),
            completion_tokens=usage.get("completion_tokens"),
            latency_ms=latency_ms,
            model=used_model,
        )
