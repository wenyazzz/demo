"""应用配置模块。

使用 pydantic-settings 的 BaseSettings 从环境变量读取配置，
所有配置项均提供默认值，便于本地开发与容器化部署。
"""
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置项。"""

    # 允许从 .env 文件加载，且环境变量名不区分大小写
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 应用名称
    APP_NAME: str = "ReproPilot"

    # 服务端口（云平台通过 PORT 注入）
    PORT: int = 8000

    # 数据库：优先使用 DATABASE_URL（云平台注入），否则用 MySQL 配置；
    # 若 MYSQL_HOST 为空或 "sqlite" 则回退到 SQLite（便于云部署 Demo）
    DATABASE_URL: str = ""

    # MySQL 数据库连接配置
    MYSQL_HOST: str = "mysql"
    MYSQL_PORT: int = 3306
    MYSQL_DB: str = "repropilot"
    MYSQL_USER: str = "repropilot"
    MYSQL_PASSWORD: str = "repropilot"

    # SQLite 数据库文件路径（MYSQL_HOST 为空时使用）
    SQLITE_PATH: str = "data/repropilot.db"

    # 是否启用沙箱（云平台无 Docker 时设为 false，跳过沙箱验证）
    SANDBOX_ENABLED: bool = True

    # 各 AI 服务商 API Key
    DEEPSEEK_API_KEY: str = ""
    QWEN_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    CLAUDE_API_KEY: str = ""

    # 默认 AI 服务商
    DEFAULT_AI_PROVIDER: str = "deepseek"

    # 沙箱资源限制
    SANDBOX_CPU_LIMIT: int = 1
    SANDBOX_MEM_LIMIT_MB: int = 512
    SANDBOX_TIMEOUT_SEC: int = 180

    # 上传文件大小上限（MB）
    MAX_UPLOAD_SIZE_MB: int = 50

    # Git 克隆超时时间（秒）
    GIT_CLONE_TIMEOUT_SEC: int = 120

    # 任务最大重试次数
    MAX_RETRY: int = 2

    # 工作区根目录（任务代码接入的工作区根路径，相对路径基于后端服务运行目录）
    WORKSPACE_ROOT: str = "workspace"

    # CORS 允许的来源（逗号分隔字符串，如 "http://localhost:5173,http://localhost"）
    CORS_ORIGINS: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        """将逗号分隔的 CORS 来源字符串解析为列表。"""
        return [item.strip() for item in self.CORS_ORIGINS.split(",") if item.strip()]

    def get_database_url(self) -> str:
        """组装 SQLAlchemy 数据库连接串。

        优先级：
        1. DATABASE_URL 环境变量（云平台注入，如 mysql://... 或 postgres://...）
        2. MYSQL_HOST 为空或 "sqlite" 时使用 SQLite（云部署 Demo）
        3. MySQL 配置
        """
        # 1. 云平台注入的完整连接串
        if self.DATABASE_URL:
            return self.DATABASE_URL

        # 2. SQLite 回退（无 MySQL 环境时）
        if not self.MYSQL_HOST or self.MYSQL_HOST.lower() == "sqlite":
            # 确保 SQLite 目录存在
            from pathlib import Path
            db_path = Path(self.SQLITE_PATH)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            return f"sqlite:///{db_path.as_posix()}"

        # 3. MySQL
        return (
            f"mysql+pymysql://{self.MYSQL_USER}:{self.MYSQL_PASSWORD}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DB}?charset=utf8mb4"
        )

    def is_sqlite(self) -> bool:
        """是否使用 SQLite。"""
        if self.DATABASE_URL:
            return self.DATABASE_URL.startswith("sqlite")
        return not self.MYSQL_HOST or self.MYSQL_HOST.lower() == "sqlite"


# 全局单例配置
settings = Settings()
