# 基础镜像：Python 3.11 精简版
FROM python:3.11-slim

# 设置工作目录
WORKDIR /app

# 设置环境变量，避免 Python 生成 .pyc 文件并实时刷新日志
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# 先复制依赖文件并安装，利用 Docker 层缓存
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY app ./app

# 暴露服务端口
EXPOSE 8000

# 启动 uvicorn 服务
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
