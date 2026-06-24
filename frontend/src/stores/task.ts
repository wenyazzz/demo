// 任务 Pinia store：管理任务列表 / 当前任务 / 创建任务
import { defineStore } from 'pinia'
import { ref } from 'vue'
import * as taskApi from '@/api/task'
import type {
  Task,
  TaskDetail,
  TaskListQuery,
  CreateTaskParams,
  PageResult
} from '@/types/task'

export const useTaskStore = defineStore('task', () => {
  // 任务列表
  const taskList = ref<Task[]>([])
  // 总数（分页）
  const total = ref(0)
  // 当前任务详情
  const currentTask = ref<TaskDetail | null>(null)
  // 加载状态
  const loading = ref(false)

  // 拉取任务列表（GET /api/tasks?status=&page=&size=）
  async function fetchTasks(params: TaskListQuery = {}) {
    loading.value = true
    try {
      const res: PageResult<Task> = await taskApi.getTasks(params)
      taskList.value = res.items ?? []
      total.value = res.total ?? 0
    } finally {
      loading.value = false
    }
  }

  // 拉取任务详情（GET /api/tasks/{id}）
  async function fetchTask(id: number) {
    loading.value = true
    try {
      currentTask.value = await taskApi.getTask(id)
      return currentTask.value
    } finally {
      loading.value = false
    }
  }

  // 创建任务（JSON 形式，用于 git / snippet 接入）
  // 返回后端 TaskOut（含 id），调用方据此跳转详情
  async function createTask(params: CreateTaskParams) {
    return await taskApi.createTaskJson(params)
  }

  // 创建任务（FormData 形式，用于 zip 上传 / 通用 multipart 提交）
  async function createTaskWithFile(formData: FormData) {
    return await taskApi.createTask(formData)
  }

  return {
    taskList,
    total,
    currentTask,
    loading,
    fetchTasks,
    fetchTask,
    createTask,
    createTaskWithFile
  }
})
