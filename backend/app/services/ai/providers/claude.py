"""Claude 提供商实现。

Claude API 与 OpenAI 不兼容：
- 请求头使用 x-api-key 与 anthropic-version
- system 消息需放在请求体顶层 system 字段
- 响应内容在 content[0].text
- usage 字段为 input_tokens / output_tokens
"""
import time

import httpx

from app.core.config import settings
from app.services.ai.base import AIProvider, ChatMessage, ChatResult


class ClaudeProvider(AIProvider):
    """Claude 提供商。"""

    name = "claude"
    default_model = "claude-3-5-sonnet-20241022"
    api_base = "https://api.anthropic.com/v1/messages"
    anthropic_version = "2023-06-01"

    def chat(
        self,
        messages: list[ChatMessage],
        model: str = "",
        temperature: float = 0.2,
        timeout: int = 120,
    ) -> ChatResult:
        """调用 Claude 聊天接口。"""
        api_key = settings.CLAUDE_API_KEY
        if not api_key:
            raise ValueError("Claude API key 未配置")

        used_model = model or self.default_model

        # 拆分 system 消息与对话消息
        system_text = ""
        conversation: list[dict] = []
        for m in messages:
            if m.role == "system":
                # 多条 system 拼接
                if system_text:
                    system_text += "\n\n" + m.content
                else:
                    system_text = m.content
            else:
                conversation.append({"role": m.role, "content": m.content})

        payload = {
            "model": used_model,
            "messages": conversation,
            "temperature": temperature,
            "max_tokens": 4096,
        }
        if system_text:
            payload["system"] = system_text

        headers = {
            "x-api-key": api_key,
            "anthropic-version": self.anthropic_version,
            "Content-Type": "application/json",
        }

        start = time.time()
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(self.api_base, json=payload, headers=headers)
                resp.raise_for_status()
        except httpx.HTTPError as e:
            raise RuntimeError(f"Claude 调用失败: {e}") from e

        latency_ms = int((time.time() - start) * 1000)
        data = resp.json()

        # content 是数组，取第一段 text
        content_blocks = data.get("content", []) or []
        if content_blocks and isinstance(content_blocks, list):
            content = content_blocks[0].get("text", "")
        else:
            content = ""

        usage = data.get("usage", {}) or {}
        return ChatResult(
            content=content,
            prompt_tokens=usage.get("input_tokens"),
            completion_tokens=usage.get("output_tokens"),
            latency_ms=latency_ms,
            model=used_model,
        )
