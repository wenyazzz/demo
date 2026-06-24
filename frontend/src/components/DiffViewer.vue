<script setup lang="ts">
// 补丁 diff 高亮组件：使用 diff2html 渲染 diff 字符串
import { computed } from 'vue'
import { html as renderDiffHtml } from 'diff2html'
import 'diff2html/bundles/css/diff2html.min.css'

const props = defineProps<{
  // diff 字符串（unified diff 格式）
  diff?: string
  // 文件名标题（可选）
  title?: string
}>()

// 渲染后的 HTML
const html = computed(() => {
  if (!props.diff) return ''
  try {
    // outputFormat / matching 走 diff2html 默认值（line-by-line / lines）
    return renderDiffHtml(props.diff, { drawFileList: false })
  } catch {
    return `<pre>${escapeHtml(props.diff)}</pre>`
  }
})

// 简单 HTML 转义
function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
}
</script>

<template>
  <div class="diff-viewer">
    <div v-if="title" class="diff-title">{{ title }}</div>
    <div v-if="diff" class="diff-content viewer-box" v-html="html"></div>
    <el-empty v-else description="暂无补丁内容" :image-size="60" />
  </div>
</template>

<style scoped>
.diff-viewer {
  width: 100%;
}

.diff-title {
  font-weight: 600;
  margin-bottom: 8px;
  color: #303133;
}

.diff-content {
  font-size: 13px;
}
</style>
