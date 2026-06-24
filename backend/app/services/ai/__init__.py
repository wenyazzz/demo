"""M3 AI 编排服务包。

提供多 AI 提供商抽象、分阶段调用 pipeline 与调用记录能力。
"""
from app.services.ai.base import AIProvider, ChatMessage, ChatResult
from app.services.ai.pipeline import (
    AnalysisResult,
    FailingTestResult,
    PatchResult,
    ReproduceResult,
    extract_json,
)
from app.services.ai.service import AIService

# 全局单例
ai_service = AIService()

__all__ = [
    "ai_service",
    "AIService",
    "AIProvider",
    "ChatMessage",
    "ChatResult",
    "AnalysisResult",
    "ReproduceResult",
    "FailingTestResult",
    "PatchResult",
    "extract_json",
]
