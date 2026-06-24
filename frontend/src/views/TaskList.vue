<script setup lang="ts">
// 任务列表页：表格 + 分页 + 状态筛选 + 刷新
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useTaskStore } from '@/stores/task'
import { TaskStatus } from '@/types/task'
import type { Task, TaskStatus as TaskStatusType } from '@/types/task'
import { Refresh } from '@element-plus/icons-vue'

const router = useRouter()
const taskStore = useTaskStore()

// 筛选条件
const filters = reactive({
  status: '' as TaskStatusType | ''
})

// 分页
const page = ref(1)
const size = ref(20)

// 状态选项（与后端任务状态值对齐）
const statusOptions = [
  { label: '全部', value: '' },
  { label: '已创建', value: TaskStatus.Created },
  { label: '代码接入', value: TaskStatus.Ingesting },
  { label: '问题分析', value: TaskStatus.Analyzing },
  { label: '复现生成', value: TaskStatus.Reproducing },
  { label: '测试生成', value: TaskStatus.TestingGenerating },
  { label: '补丁生成', value: TaskStatus.PatchGenerating },
  { label: '沙箱验证', value: TaskStatus.SandboxValidating },
  { label: '报告生成', value: TaskStatus.Reporting },
  { label: '完成', value: TaskStatus.Done },
  { label: '失败', value: TaskStatus.Failed }
]

// 状态对应的标签类型
function statusTagType(status: TaskStatusType): 'success' | 'info' | 'warning' | 'danger' | '' {
  switch (status) {
    case TaskStatus.Done:
      return 'success'
    case TaskStatus.Failed:
      return 'danger'
    case TaskStatus.Created:
      return 'info'
    default:
      return 'warning'
  }
}

// 状态中文标签
function statusLabel(status: TaskStatusType): string {
  const item = statusOptions.find((o) => o.value === status)
  return item ? item.label : status
}

// 加载列表
async function loadList() {
  await taskStore.fetchTasks({
    status: filters.status || undefined,
    page: page.value,
    size: size.value
  })
}

// 筛选变化
function handleFilterChange() {
  page.value = 1
  loadList()
}

// 分页变化
function handlePageChange(p: number) {
  page.value = p
  loadList()
}

function handleSizeChange(s: number) {
  size.value = s
  page.value = 1
  loadList()
}

// 跳转详情
function goDetail(row: Task) {
  router.push(`/tasks/${row.id}`)
}

// 手动刷新
function handleRefresh() {
  loadList()
}

// 格式化时间
function formatTime(t: string): string {
  if (!t) return '-'
  return t.replace('T', ' ').slice(0, 19)
}

onMounted(() => {
  loadList()
})
</script>

<template>
  <div class="task-list">
    <el-card shadow="never">
      <template #header>
        <div class="card-header">
          <span class="card-title">任务列表</span>
          <div class="header-actions">
            <el-select
              v-model="filters.status"
              placeholder="状态筛选"
              style="width: 160px"
              @change="handleFilterChange"
            >
              <el-option
                v-for="opt in statusOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
            <el-button :icon="Refresh" @click="handleRefresh" :loading="taskStore.loading">
              刷新
            </el-button>
          </div>
        </div>
      </template>

      <el-table
        :data="taskStore.taskList"
        v-loading="taskStore.loading"
        border
        stripe
        style="width: 100%"
      >
        <el-table-column prop="id" label="ID" width="80" />
        <el-table-column label="标题" min-width="180" show-overflow-tooltip>
          <template #default="{ row }">
            <el-button type="primary" link @click="goDetail(row)">
              {{ row.title || `任务 #${row.id}` }}
            </el-button>
          </template>
        </el-table-column>
        <el-table-column label="状态" width="120">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small">
              {{ statusLabel(row.status) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="language" label="语言" width="110">
          <template #default="{ row }">{{ row.language || '-' }}</template>
        </el-table-column>
        <el-table-column prop="ingest_type" label="接入方式" width="100">
          <template #default="{ row }">{{ row.ingest_type || '-' }}</template>
        </el-table-column>
        <el-table-column prop="ai_provider" label="AI 提供商" width="120">
          <template #default="{ row }">{{ row.ai_provider || '-' }}</template>
        </el-table-column>
        <el-table-column label="创建时间" width="170">
          <template #default="{ row }">{{ formatTime(row.created_at) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="100" fixed="right">
          <template #default="{ row }">
            <el-button type="primary" link size="small" @click="goDetail(row)">
              查看
            </el-button>
          </template>
        </el-table-column>
      </el-table>

      <div class="pagination-wrapper">
        <el-pagination
          v-model:current-page="page"
          v-model:page-size="size"
          :total="taskStore.total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="handlePageChange"
          @size-change="handleSizeChange"
        />
      </div>
    </el-card>
  </div>
</template>

<style scoped>
.task-list {
  width: 100%;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.header-actions {
  display: flex;
  align-items: center;
  gap: 12px;
}

.card-title {
  font-size: 16px;
  font-weight: 600;
}

.pagination-wrapper {
  margin-top: 16px;
  display: flex;
  justify-content: flex-end;
}
</style>
