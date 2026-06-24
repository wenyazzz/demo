"""通义千问 Qwen 提供商实现。

通过阿里云 DashScope 的 OpenAI 兼容模式调用，
请求与响应字段与 OpenAI 保持一致。
"""
import time

import httpx

from app.core.config import settings
from app.services.ai.base import AIProvider, ChatMessage, ChatResult


class QwenProvider(AIProvider):
    """通义千问 Qwen 提供商。"""

    name = "qwen"
    default_model = "qwen-plus"
    api_base = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"

    def chat(
        self,
        messages: list[ChatMessage],
        model: str = "",
        temperature: float = 0.2,
        timeout: int = 120,
    ) -> ChatResult:
        """调用 Qwen 聊天接口。"""
        api_key = settings.QWEN_API_KEY
        if not api_key:
            raise ValueError("Qwen API key 未配置")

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
            raise RuntimeError(f"Qwen 调用失败: {e}") from e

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
