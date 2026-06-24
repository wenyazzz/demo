// 任务相关接口封装
import axios from 'axios'
import { get, post, put } from './request'
import type {
  Task,
  TaskDetail,
  TaskResult,
  SandboxRun,
  TaskListQuery,
  PageResult,
  CreateTaskParams,
  SettingOut,
  ProviderInfo
} from '@/types/task'

// 创建任务（multipart/form-data，用于 zip 上传 / git / snippet 等场景）
// 后端 POST /api/tasks 接收 multipart/form-data，统一走 FormData
export function createTask(formData: FormData): Promise<TaskDetail> {
  return post('/tasks', formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

// 创建任务（JSON 形式，用于 git / snippet 接入；后端同样支持 JSON）
export function createTaskJson(params: CreateTaskParams): Promise<TaskDetail> {
  return post('/tasks', params)
}

// 任务列表（GET /api/tasks?status=&page=1&size=20）
export function getTasks(query: TaskListQuery = {}): Promise<PageResult<Task>> {
  return get('/tasks', query)
}

// 任务详情（GET /api/tasks/{id}，返回 TaskOut）
export function getTask(taskId: number): Promise<TaskDetail> {
  return get(`/tasks/${taskId}`)
}

// 任务结果（GET /api/tasks/{id}/result，返回 { task_id, status, progress, artifacts }）
export function getTaskResult(taskId: number): Promise<TaskResult> {
  return get(`/tasks/${taskId}/result`)
}

// 任务报告（GET /api/tasks/{id}/report，返回 text/markdown 纯文本）
// 注意：后端返回 text/markdown，需绕过拦截器的 JSON 解包，使用独立的 axios 请求并指定 responseType: 'text'
export function getTaskReport(taskId: number): Promise<string> {
  return axios
    .get(`/api/tasks/${taskId}/report`, {
      responseType: 'text',
      transformResponse: [(data) => data] // 不做任何 JSON 解析
    })
    .then((res) => res.data)
}

// 沙箱执行日志（GET /api/tasks/{id}/runs，返回 SandboxRunOut[]）
export function getTaskRuns(taskId: number): Promise<SandboxRun[]> {
  return get(`/tasks/${taskId}/runs`)
}

// 读取系统配置（GET /api/settings，返回 SettingOut[]）
export function getSettings(): Promise<SettingOut[]> {
  return get('/settings')
}

// 更新单个配置项（PUT /api/settings/{key}，body { value: string }）
export function updateSetting(key: string, value: string): Promise<SettingOut> {
  return put(`/settings/${encodeURIComponent(key)}`, { value })
}

// 获取 AI 提供商列表（GET /api/providers，返回 ProviderInfo[]）
export function getProviders(): Promise<ProviderInfo[]> {
  return get('/providers')
}
