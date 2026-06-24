"""AIService 主服务。

管理多个 AI 提供商，封装调用与调用记录写入 ai_calls 表的逻辑。
"""
from typing import Optional

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.task import AICall
from app.services.ai.base import AIProvider, ChatMessage, ChatResult
from app.services.ai.providers import (
    ClaudeProvider,
    DeepSeekProvider,
    OpenAIProvider,
    QwenProvider,
)


class AIService:
    """AI 服务：管理 provider 注册表，封装调用与调用记录。"""

    def __init__(self):
        # 注册所有内置提供商
        self._providers: dict[str, AIProvider] = {
            "deepseek": DeepSeekProvider(),
            "qwen": QwenProvider(),
            "openai": OpenAIProvider(),
            "claude": ClaudeProvider(),
        }

    def get_provider(self, name: str) -> AIProvider:
        """获取指定名称的提供商。

        Raises:
            ValueError: 提供商不存在。
        """
        provider = self._providers.get(name)
        if provider is None:
            raise ValueError(f"未知的 AI 提供商: {name}")
        return provider

    def chat(
        self,
        task_id: int,
        stage: str,
        messages: list[ChatMessage],
        provider: Optional[str] = None,
        model: str = "",
        db_session: Optional[Session] = None,
    ) -> ChatResult:
        """调用 AI 并记录到 ai_calls 表。

        Args:
            task_id: 任务 ID。
            stage: 调用所属阶段。
            messages: 消息列表。
            provider: 提供商名称，为 None 时使用默认提供商。
            model: 模型名，为空时使用提供商默认模型。
            db_session: 可选数据库会话，未提供则新建 SessionLocal。

        Returns:
            ChatResult 调用结果。

        Raises:
            ValueError: 提供商不存在或 key 未配置。
            RuntimeError: 调用失败。
        """
        used_provider_name = provider or settings.DEFAULT_AI_PROVIDER
        provider_obj = self.get_provider(used_provider_name)

        # 调用并记录
        success = 0
        error_msg: Optional[str] = None
        result: Optional[ChatResult] = None
        try:
            result = provider_obj.chat(messages, model=model)
            success = 1
        except Exception as e:
            error_msg = str(e)
            # 记录失败信息后重新抛出
            self._record_call(
                task_id=task_id,
                stage=stage,
                provider_name=used_provider_name,
                model=model or provider_obj.default_model,
                result=None,
                success=0,
                error_msg=error_msg,
                db_session=db_session,
            )
            raise

        # 记录成功调用
        self._record_call(
            task_id=task_id,
            stage=stage,
            provider_name=used_provider_name,
            model=result.model,
            result=result,
            success=1,
            error_msg=None,
            db_session=db_session,
        )
        return result

    def _record_call(
        self,
        task_id: int,
        stage: str,
        provider_name: str,
        model: str,
        result: Optional[ChatResult],
        success: int,
        error_msg: Optional[str],
        db_session: Optional[Session],
    ) -> None:
        """写入一条 AICall 记录。

        若 db_session 为 None，则新建 SessionLocal 并在写入后关闭。
        """
        own_session = False
        if db_session is None:
            db_session = SessionLocal()
            own_session = True
        try:
            call = AICall(
                task_id=task_id,
                stage=stage,
                provider=provider_name,
                model=model,
                prompt_tokens=result.prompt_tokens if result else None,
                completion_tokens=result.completion_tokens if result else None,
                latency_ms=result.latency_ms if result else None,
                success=success,
                error_msg=error_msg,
            )
            db_session.add(call)
            db_session.commit()
        except Exception:
            # 记录失败不应影响主流程，回滚后吞掉异常
            db_session.rollback()
        finally:
            if own_session:
                db_session.close()

    def list_providers(self) -> list[dict]:
        """返回可用提供商列表。

        每项含 name、default_model、configured（API key 是否已配置）。
        """
        key_map = {
            "deepseek": settings.DEEPSEEK_API_KEY,
            "qwen": settings.QWEN_API_KEY,
            "openai": settings.OPENAI_API_KEY,
            "claude": settings.CLAUDE_API_KEY,
        }
        result: list[dict] = []
        for name, provider in self._providers.items():
            result.append(
                {
                    "name": name,
                    "default_model": provider.default_model,
                    "configured": bool(key_map.get(name)),
                }
            )
        return result
