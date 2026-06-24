# 前端构建阶段
FROM node:20-alpine AS build

WORKDIR /app

# 先复制依赖文件，利用层缓存
COPY package.json package-lock.json* ./
RUN npm ci || npm install

# 复制源码并构建
COPY . .
RUN npm run build

# 运行阶段：Nginx 托管静态资源
FROM nginx:alpine

# 复制构建产物
COPY --from=build /app/dist /usr/share/nginx/html

# 复制 Nginx 配置
COPY nginx.conf /etc/nginx/conf.d/default.conf

EXPOSE 80

CMD ["nginx", "-g", "daemon off;"]
