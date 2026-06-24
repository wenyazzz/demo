"""沙箱执行服务子包。"""
from app.services.sandbox.service import SandboxResult, SandboxService

# 全局服务单例
sandbox_service = SandboxService()

__all__ = ["SandboxService", "SandboxResult", "sandbox_service"]
