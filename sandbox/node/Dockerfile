# ReproPilot JS/TS 沙箱镜像
# 用于在隔离环境中运行 JavaScript/TypeScript 代码与测试（Jest / Vitest）
FROM node:20-bookworm-slim

# 安装 git（Git 接入场景克隆需要）
RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

# 创建非 root 用户运行任务
RUN groupadd -r repropilot && useradd -r -g repropilot -m -d /home/repropilot repropilot

WORKDIR /workspace

# 预装常用测试框架（按需安装，避免镜像过大）
RUN npm config set registry https://registry.npmmirror.com \
    && npm install -g jest vitest \
    && npm cache clean --force

# 切换非 root 用户
USER repropilot

# 默认交互式 shell，由后端通过 docker SDK 传入命令执行
CMD ["bash"]
