"""FastAPI 应用入口。

创建应用实例、配置 CORS、注册路由、启动时建表、提供健康检查。
云部署时同时托管前端静态文件（单容器模式）。
"""
import logging
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.tasks import router, settings_router, providers_router, ws_router
from app.core.config import settings
from app.core.database import init_db
from app.core.exceptions import register_exception_handlers

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    app = FastAPI(
        title="ReproPilot API",
        description="AI Bug 修复系统后端服务",
        version="0.1.0",
    )

    # CORS 中间件
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册全局异常处理
    register_exception_handlers(app)

    # 注册路由
    app.include_router(router)
    app.include_router(settings_router)
    app.include_router(providers_router)
    app.include_router(ws_router)

    # 健康检查
    @app.get("/health", tags=["健康检查"], summary="健康检查")
    def health():
        return {"status": "ok", "sandbox_enabled": settings.SANDBOX_ENABLED}

    # 启动事件：建表
    @app.on_event("startup")
    def on_startup():
        logger.info("应用启动，开始初始化数据库表结构...")
        try:
            init_db()
            logger.info("数据库表结构初始化完成")
        except Exception as e:
            logger.error(f"数据库初始化失败: {e}")

    # 托管前端静态文件（单容器部署模式）
    # 前端构建产物位于 static/ 目录
    static_dir = Path(__file__).parent.parent / "static"
    if static_dir.is_dir():
        # 挂载静态资源（js/css/图片等）
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")

        # SPA 回退：所有非 API/WS 路由返回 index.html
        from fastapi.responses import FileResponse

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa_fallback(full_path: str):
            # 优先匹配静态文件
            file_path = static_dir / full_path
            if full_path and file_path.is_file():
                return FileResponse(file_path)
            # 其余回退到 index.html（Vue Router history 模式）
            index_path = static_dir / "index.html"
            if index_path.is_file():
                return FileResponse(index_path)
            return {"detail": "Not Found"}

        logger.info("前端静态文件已挂载: %s", static_dir)

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=settings.PORT)
