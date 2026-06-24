<script setup lang="ts">
// Markdown 渲染组件：使用 markdown-it 渲染
import { computed } from 'vue'
import MarkdownIt from 'markdown-it'

const props = defineProps<{
  // Markdown 文本
  content?: string
}>()

// 创建 markdown-it 实例
const md = new MarkdownIt({
  html: false,
  linkify: true,
  breaks: true
})

// 渲染后的 HTML
const html = computed(() => {
  if (!props.content) return ''
  try {
    return md.render(props.content)
  } catch {
    return `<pre>${escapeHtml(props.content)}</pre>`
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
  <div class="markdown-viewer">
    <div v-if="content" class="markdown-body viewer-box" v-html="html"></div>
    <el-empty v-else description="暂无报告内容" :image-size="60" />
  </div>
</template>

<style scoped>
.markdown-viewer {
  width: 100%;
}

.markdown-body {
  line-height: 1.7;
  color: #303133;
}

.markdown-body :deep(h1),
.markdown-body :deep(h2),
.markdown-body :deep(h3) {
  margin-top: 16px;
  margin-bottom: 8px;
  font-weight: 600;
}

.markdown-body :deep(pre) {
  background: #f6f8fa;
  padding: 12px;
  border-radius: 4px;
  overflow: auto;
}

.markdown-body :deep(code) {
  font-family: Consolas, Monaco, 'Courier New', monospace;
  font-size: 13px;
}

.markdown-body :deep(p) {
  margin: 8px 0;
}

.markdown-body :deep(ul),
.markdown-body :deep(ol) {
  padding-left: 24px;
}
</style>
