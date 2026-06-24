<script setup lang="ts">
// 阶段进度组件：顶部 el-progress 百分比 + el-steps 展示状态机各阶段
// 当前阶段高亮，failed 标红
import { computed } from 'vue'
import { TaskStatus } from '@/types/task'

const props = defineProps<{
  // 当前任务状态
  status?: TaskStatus | string
  // 进度百分比（可选，未传时根据 status 推算）
  progress?: number
}>()

// 状态机阶段顺序（与后端任务状态值对齐）
const stages = [
  { key: TaskStatus.Created, title: '已创建', desc: '任务已创建' },
  { key: TaskStatus.Ingesting, title: '代码接入', desc: '解析代码接入' },
  { key: TaskStatus.Analyzing, title: '问题分析', desc: '定位可疑范围' },
  { key: TaskStatus.Reproducing, title: '复现生成', desc: '生成复现步骤' },
  { key: TaskStatus.TestingGenerating, title: '测试生成', desc: '生成失败测试' },
  { key: TaskStatus.PatchGenerating, title: '补丁生成', desc: '生成修复补丁' },
  { key: TaskStatus.SandboxValidating, title: '沙箱验证', desc: '执行测试验证' },
  { key: TaskStatus.Reporting, title: '报告生成', desc: '生成修复报告' },
  { key: TaskStatus.Done, title: '完成', desc: '任务完成' }
]

// 是否失败
const isFailed = computed(() => props.status === TaskStatus.Failed)

// 是否完成
const isDone = computed(() => props.status === TaskStatus.Done)

// 当前阶段索引（failed 时定位到失败前的阶段）
const currentStageIndex = computed(() => {
  if (!props.status) return 0
  const idx = stages.findIndex((s) => s.key === props.status)
  return idx >= 0 ? idx : 0
})

// 进度百分比：优先使用传入值，否则按阶段索引推算
const progressPercent = computed(() => {
  if (typeof props.progress === 'number' && !Number.isNaN(props.progress)) {
    return Math.min(100, Math.max(0, props.progress))
  }
  if (isDone.value) return 100
  if (isFailed.value) {
    // 失败时显示当前阶段对应的百分比
    return Math.round((currentStageIndex.value / stages.length) * 100)
  }
  return Math.round(((currentStageIndex.value + 1) / stages.length) * 100)
})

// el-progress 状态：success / exception / warning
const progressStatus = computed<'success' | 'exception' | 'warning' | undefined>(() => {
  if (isDone.value) return 'success'
  if (isFailed.value) return 'exception'
  return undefined
})

// 各步骤状态：wait / process / success / error
function stepStatus(index: number): 'wait' | 'process' | 'success' | 'error' {
  if (isFailed.value && index === currentStageIndex.value) return 'error'
  if (index < currentStageIndex.value) return 'success'
  if (index === currentStageIndex.value) return 'process'
  return 'wait'
}
</script>

<template>
  <div class="stage-progress">
    <!-- 顶部进度条 -->
    <div class="progress-header">
      <span class="status-tag" :class="{ failed: isFailed, done: isDone }">
        {{ isFailed ? '任务失败' : isDone ? '任务完成' : '进行中' }}
      </span>
      <el-progress
        :percentage="progressPercent"
        :status="progressStatus"
        :stroke-width="14"
        class="progress-bar"
      />
    </div>

    <!-- 阶段步骤 -->
    <el-steps align-center>
      <el-step
        v-for="(stage, index) in stages"
        :key="stage.key"
        :title="stage.title"
        :description="stage.desc"
        :status="stepStatus(index)"
      />
    </el-steps>
  </div>
</template>

<style scoped>
.stage-progress {
  width: 100%;
}

.progress-header {
  display: flex;
  align-items: center;
  gap: 16px;
  margin-bottom: 20px;
}

.status-tag {
  padding: 4px 12px;
  border-radius: 4px;
  font-size: 13px;
  background: #ecf5ff;
  color: #409eff;
  border: 1px solid #d9ecff;
  white-space: nowrap;
}

.status-tag.failed {
  background: #fef0f0;
  color: #f56c6c;
  border-color: #fde2e2;
}

.status-tag.done {
  background: #f0f9eb;
  color: #67c23a;
  border-color: #e1f3d8;
}

.progress-bar {
  flex: 1;
}
</style>
