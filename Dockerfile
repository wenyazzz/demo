# ReproPilot 单容器部署 Dockerfile（前端 + 后端合一）
# 适用于 Railway / Render 等云平台，无需 MySQL（使用 SQLite）

# ========== 阶段1：构建前端 ==========
FROM node:20-alpine AS frontend-build

WORKDIR /frontend

# 复制依赖文件，利用层缓存
COPY frontend/package.json frontend/package-lock.json* ./
RUN npm config set registry https://registry.npmmirror.com && npm ci || npm install

# 复制源码并构建
COPY frontend/ ./
RUN npm run build

# ========== 阶段2：构建后端 + 前端静态文件 ==========
FROM python:3.11-slim

WORKDIR /app

# 安装系统依赖（git 用于代码接入的 Git 克隆）
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# 安装 Python 依赖
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 复制后端代码
COPY backend/app ./app

# 复制前端构建产物到 static/ 目录（后端 main.py 会自动托管）
COPY --from=frontend-build /frontend/dist ./static

# 创建数据目录（SQLite 数据库与工作区）
RUN mkdir -p /app/data /app/workspace

# 环境变量默认值（云平台可通过面板覆盖）
ENV MYSQL_HOST=sqlite \
    SANDBOX_ENABLED=false \
    PORT=8000 \
    CORS_ORIGINS="*" \
    PYTHONUNBUFFERED=1

EXPOSE 8000

# 启动命令
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
