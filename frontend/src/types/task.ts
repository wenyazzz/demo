// ReproPilot 任务相关 TypeScript 类型定义
// 字段对应后端 tasks / task_artifacts / sandbox_runs / ai_calls 数据表

// 任务状态机：created -> ingesting -> analyzing -> reproducing
//          -> testing_generating -> patch_generating
//          -> sandbox_validating -> reporting -> done (-> failed)
export enum TaskStatus {
  Created = 'created',
  Ingesting = 'ingesting',
  Analyzing = 'analyzing',
  Reproducing = 'reproducing',
  TestingGenerating = 'testing_generating',
  PatchGenerating = 'patch_generating',
  SandboxValidating = 'sandbox_validating',
  Reporting = 'reporting',
  Done = 'done',
  Failed = 'failed'
}

// 代码接入方式
export type IngestType = 'zip' | 'git' | 'snippet'

// 项目语言
export type Language = 'javascript' | 'typescript' | 'python'

// 测试框架
export type TestFramework = 'jest' | 'vitest' | 'pytest' | 'unittest'

// AI 提供商（字符串形式，后端返回的 name 可能动态扩展）
export type AiProvider = string

// 任务产物阶段（与后端 TaskArtifactOut.stage 对齐）
export type ArtifactStage = 'analysis' | 'reproduce' | 'test' | 'patch' | 'report'

// 任务产物类型（与后端 TaskArtifactOut.kind 对齐）
export type ArtifactKind =
  | 'structure'
  | 'analysis'
  | 'steps'
  | 'code'
  | 'failing_run'
  | 'diff'
  | 'validation'
  | 'markdown'

// 沙箱执行类型（与后端 SandboxRunOut.run_type 对齐）
export type SandboxRunType =
  | 'install_deps'
  | 'failing_test'
  | 'apply_patch'
  | 'patched_test'
  | 'regression'

// 沙箱执行状态（与后端 SandboxRunOut.status 对齐）
export type SandboxRunStatus = 'success' | 'failed' | 'error' | 'timeout'

// 任务表 tasks（对应后端 TaskOut）
export interface Task {
  id: number
  title: string
  description: string
  log_snippet?: string
  ingest_type: IngestType
  ingest_ref?: string
  language?: Language
  test_framework?: TestFramework
  ai_provider?: AiProvider
  ai_model?: string
  status: TaskStatus | string
  progress: number
  error_msg?: string
  created_at: string
  updated_at: string
}

// 任务详情（GET /api/tasks/{id} 返回 TaskOut，这里复用 Task 类型）
export type TaskDetail = Task

// 任务产物表 task_artifacts（对应后端 TaskArtifactOut）
export interface TaskArtifact {
  id: number
  task_id: number
  stage: ArtifactStage | string
  kind: ArtifactKind | string
  content: string
  created_at: string
}

// 任务结果（GET /api/tasks/{id}/result）
export interface TaskResult {
  task_id: number
  status: string
  progress: number
  artifacts: TaskArtifact[]
}

// 沙箱执行记录表 sandbox_runs（对应后端 SandboxRunOut）
export interface SandboxRun {
  id: number
  task_id: number
  run_type: SandboxRunType | string
  status: SandboxRunStatus | string
  exit_code: number
  stdout?: string
  stderr?: string
  duration_ms?: number
  started_at: string
  finished_at?: string
}

// AI 调用记录表 ai_calls
export interface AiCall {
  id: number
  task_id: number
  stage: string
  provider: AiProvider
  model: string
  prompt_tokens?: number
  completion_tokens?: number
  latency_ms?: number
  success: boolean
  error_msg?: string
  created_at: string
}

// 后端统一响应包装
export interface ResponseWrapper<T> {
  code: number
  message: string
  data: T
}

// 分页结果（GET /api/tasks 返回 PageData<TaskOut>）
export interface PageResult<T> {
  items: T[]
  total: number
  page: number
  size: number
}

// 创建任务请求参数（JSON 形式，用于 git / snippet 接入）
export interface CreateTaskParams {
  description: string
  log_snippet?: string
  ingest_type: IngestType
  git_url?: string
  git_branch?: string
  snippet?: string
  snippet_lang?: string
  language?: string
  ai_provider?: AiProvider
}

// 任务列表查询参数
export interface TaskListQuery {
  status?: TaskStatus | string | ''
  page?: number
  size?: number
}

// ============== 产物 content 解析后的结构 ==============

// stage=analysis, kind=analysis
export interface ParsedAnalysis {
  problem_summary?: string
  suspicious_files?: string[]
  problem_type?: string
}

// stage=reproduce, kind=steps
export interface ParsedReproduce {
  steps?: string[]
  trigger_condition?: string
  expected?: string
  actual?: string
}

// stage=test, kind=code
export interface ParsedTestCode {
  test_file?: string
  test_code?: string
  test_command?: string
}

// stage=test, kind=failing_run
export interface ParsedFailingTest {
  status?: string
  exit_code?: number
  stdout?: string
  stderr?: string
}

// stage=patch, kind=diff
export interface ParsedPatch {
  patch_diff?: string
  changed_files?: string[]
  explanation?: string
}

// 通用执行结果结构（用于 validation 中的 apply_result / patched_test_result / regression_result）
export interface RunResult {
  status?: string
  exit_code?: number
  stdout?: string
  stderr?: string
}

// stage=patch, kind=validation
export interface ParsedValidation {
  apply_result?: RunResult
  patched_test_result?: RunResult
  regression_result?: RunResult
}

// ============== 配置 / 提供商 ==============

// 系统配置项（GET /api/settings 返回数组元素）
export interface SettingOut {
  key: string
  value: string
  updated_at?: string
}

// AI 提供商信息（GET /api/providers 返回数组元素）
export interface ProviderInfo {
  name: string
  default_model?: string
  configured: boolean
}

// ============== WebSocket 事件 ==============

// WebSocket 推送消息（/ws/tasks/{id}）
export interface WsEvent {
  event: 'stage_change' | 'done' | 'failed' | 'hello' | 'retry'
  stage?: string
  progress?: number
  status?: string
  error?: string
  attempt?: number
}
