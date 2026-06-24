"""数据库连接模块。

使用 SQLAlchemy 2.0 风格创建 engine 与 sessionmaker，
并提供 FastAPI 依赖注入用的 get_db 生成器。
支持 MySQL 与 SQLite（云部署 Demo 回退）。
"""
from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

# 根据数据库类型构造 engine 参数
_engine_kwargs: dict = {
    "pool_pre_ping": True,
    "echo": False,
}
if settings.is_sqlite():
    # SQLite 需要允许跨线程使用（FastAPI 多线程场景）
    _engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    _engine_kwargs["pool_recycle"] = 3600

# 创建全局 engine
engine = create_engine(settings.get_database_url(), **_engine_kwargs)

# 会话工厂
SessionLocal = sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False,
    expire_on_commit=False,
)


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""
    pass


def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖：提供数据库会话，请求结束自动关闭。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """启动时调用 create_all 建表（M1 阶段使用，后续切换为 alembic）。"""
    # 导入模型以确保所有表注册到 Base.metadata
    from app import models  # noqa: F401

    Base.metadata.create_all(bind=engine)
