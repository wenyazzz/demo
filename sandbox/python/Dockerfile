# ReproPilot Python 沙箱镜像
# 用于在隔离环境中运行 Python 代码与测试（pytest / unittest）
FROM python:3.11-slim

# 安装 git（Git 接入场景克隆需要）
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# 创建非 root 用户运行任务
RUN groupadd -r repropilot && useradd -r -g repropilot -m -d /home/repropilot repropilot

WORKDIR /workspace

# 预装常用测试框架
RUN pip install --no-cache-dir pytest -i https://pypi.tuna.tsinghua.edu.cn/simple

# 切换非 root 用户
USER repropilot

# 默认交互式 shell，由后端通过 docker SDK 传入命令执行
CMD ["bash"]
