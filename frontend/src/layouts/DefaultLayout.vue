<script setup lang="ts">
// 默认布局：顶部导航 + 侧边菜单 + 内容区
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Plus,
  List,
  Setting,
  Cpu
} from '@element-plus/icons-vue'

const route = useRoute()
const router = useRouter()

// 当前激活的菜单项
const activeMenu = computed(() => {
  if (route.path.startsWith('/tasks/new')) return '/tasks/new'
  if (route.path.startsWith('/tasks/') && route.path !== '/tasks') return '/tasks'
  if (route.path === '/tasks') return '/tasks'
  if (route.path === '/settings') return '/settings'
  return route.path
})

// 菜单跳转
function handleSelect(index: string) {
  router.push(index)
}
</script>

<template>
  <el-container class="layout-container">
    <!-- 顶部导航 -->
    <el-header class="layout-header">
      <div class="logo">
        <el-icon :size="22"><Cpu /></el-icon>
        <span class="logo-text">ReproPilot</span>
        <span class="logo-sub">AI Bug 修复系统</span>
      </div>
    </el-header>

    <el-container class="layout-main">
      <!-- 侧边菜单 -->
      <el-aside width="200px" class="layout-aside">
        <el-menu
          :default-active="activeMenu"
          class="side-menu"
          @select="handleSelect"
        >
          <el-menu-item index="/tasks/new">
            <el-icon><Plus /></el-icon>
            <span>创建任务</span>
          </el-menu-item>
          <el-menu-item index="/tasks">
            <el-icon><List /></el-icon>
            <span>任务列表</span>
          </el-menu-item>
          <el-menu-item index="/settings">
            <el-icon><Setting /></el-icon>
            <span>配置</span>
          </el-menu-item>
        </el-menu>
      </el-aside>

      <!-- 主内容区 -->
      <el-main class="layout-content">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<style scoped>
.layout-container {
  height: 100%;
}

.layout-header {
  display: flex;
  align-items: center;
  background: linear-gradient(90deg, #1f2d3d 0%, #2c3e50 100%);
  color: #fff;
  height: 56px;
  line-height: 56px;
  padding: 0 20px;
}

.logo {
  display: flex;
  align-items: center;
  gap: 8px;
}

.logo-text {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 1px;
}

.logo-sub {
  font-size: 12px;
  color: #c0c4cc;
  margin-left: 8px;
}

.layout-main {
  height: calc(100% - 56px);
}

.layout-aside {
  background: #fff;
  border-right: 1px solid #ebeef5;
}

.side-menu {
  border-right: none;
  height: 100%;
}

.layout-content {
  background: #f5f7fa;
  padding: 16px;
  overflow: auto;
}
</style>
