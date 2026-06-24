<script setup lang="ts">
// 任务详情页：阶段进度 / 问题分析 / 复现步骤 / 失败测试 / 修复补丁 / 验证结果 / 沙箱日志 / 报告
// 通过 WebSocket 实时接收进度，未完成任务每 5 秒轮询兜底
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage } from 'element-plus'
import { Download, Refresh } from '@element-plus/icons-vue'
import StageProgress from '@/components/StageProgress.vue'
import DiffViewer from '@/components/DiffViewer.vue'
import MarkdownViewer from '@/components/MarkdownViewer.vue'
import { getTask, getTaskReport, getTaskResult, getTaskRuns } from '@/api/task'
import { TaskStatus } from '@/types/task'
import type {
  TaskDetail,
  TaskResult,
  TaskArtifact,
  SandboxRun,
  WsEvent,
  ParsedAnalysis,
  ParsedReproduce,
  ParsedTestCode,
  ParsedFailingTest,
  ParsedPatch,
  ParsedValidation,
  RunResult
} from '@/types/task'

const route = useRoute()
const taskId = Number(route.params.id)

// 任务详情
const task = ref<TaskDetail | null>(null)
// 任务结果（含 artifacts）
const result = ref<TaskResult | null>(null)
// 沙箱执行日志
const runs = ref<SandboxRun[]>([])
// 修复报告（Markdown 文本）
const report = ref<string>('')
const loading = ref(false)
// 当前展开的沙箱日志项
const activeRunIds = ref<string[]>([])

// WebSocket 连接
let ws: WebSocket | null = null
// 轮询定时器
let pollTimer: ReturnType<typeof setInterval> | null = null

// ============== 产物解析工具 ==============

// 安全 JSON 解析：失败返回 null
function safeJsonParse<T = unknown>(text: string): T | null {
  if (!text) return null
  try {
    return JSON.parse(text) as T
  } catch {
    return null
  }
}

// 根据 stage/kind 解析 artifact.content
// - analysis/structure、report/markdown 等纯文本产物直接返回字符串
// - 其他产物先尝试 JSON.parse，失败则当纯文本处理
function parseArtifactContent(artifact: TaskArtifact): unknown {
  const { stage, kind, content } = artifact
  if (!content) return null
  // 纯文本产物
  if (stage === 'analysis' && kind === 'structure') return content
  if (stage === 'report' && kind === 'markdown') return content
  // 其他产物尝试 JSON 解析
  return safeJsonParse(content) ?? content
}

// 在 artifacts 中按 stage + kind 查找并解析
function findArtifact(stage: string, kind: string): TaskArtifact | undefined {
  return result.value?.artifacts?.find((a) => a.stage === stage && a.kind === kind)
}

// ============== 各分区解析后的数据 ==============

// 项目结构摘要（analysis/structure，纯文本）
const structureText = computed<string>(() => {
  const a = findArtifact('analysis', 'structure')
  if (!a) return ''
  const parsed = parseArtifactContent(a)
  return typeof parsed === 'string' ? parsed : ''
})

// 问题分析（analysis/analysis）
const analysis = computed<ParsedAnalysis | null>(() => {
  const a = findArtifact('analysis', 'analysis')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedAnalysis
  return null
})

// 复现步骤（reproduce/steps）
const reproduce = computed<ParsedReproduce | null>(() => {
  const a = findArtifact('reproduce', 'steps')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedReproduce
  return null
})

// 失败测试代码（test/code）
const testCode = computed<ParsedTestCode | null>(() => {
  const a = findArtifact('test', 'code')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedTestCode
  return null
})

// 失败测试执行结果（test/failing_run）
const failingRun = computed<ParsedFailingTest | null>(() => {
  const a = findArtifact('test', 'failing_run')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedFailingTest
  return null
})

// 修复补丁（patch/diff）
const patch = computed<ParsedPatch | null>(() => {
  const a = findArtifact('patch', 'diff')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedPatch
  return null
})

// 验证结果（patch/validation）
const validation = computed<ParsedValidation | null>(() => {
  const a = findArtifact('patch', 'validation')
  if (!a) return null
  const parsed = parseArtifactContent(a)
  if (parsed && typeof parsed === 'object') return parsed as ParsedValidation
  return null
})

// ============== 数据加载 ==============

// 加载任务详情
async function loadTask() {
  try {
    task.value = await getTask(taskId)
  } catch {
    // 错误已在拦截器中提示
  }
}

// 加载任务结果（artifacts）
async function loadResult() {
  try {
    result.value = await getTaskResult(taskId)
  } catch {
    result.value = null
  }
}

// 加载沙箱执行日志
async function loadRuns() {
  try {
    runs.value = await getTaskRuns(taskId)
  } catch {
    runs.value = []
  }
}

// 加载修复报告（Markdown 文本）
async function loadReport() {
  try {
    report.value = await getTaskReport(taskId)
  } catch {
    report.value = ''
  }
}

// 一次性加载全部数据
async function loadAll() {
  loading.value = true
  try {
    await loadTask()
    // 结果与日志可能在任务未完成时不存在，并行加载
    await Promise.all([loadResult(), loadRuns(), loadReport()])
  } finally {
    loading.value = false
  }
}

// 仅刷新进度相关数据（轮询时使用，避免重复加载报告）
async function refreshProgress() {
  await loadTask()
  await Promise.all([loadResult(), loadRuns()])
  // 任务完成后再加载一次报告
  if (task.value?.status === TaskStatus.Done && !report.value) {
    await loadReport()
  }
}

// ============== WebSocket 与轮询 ==============

// 任务是否处于终态
function isTerminal(status?: string): boolean {
  return status === TaskStatus.Done || status === TaskStatus.Failed
}

// 启动轮询（任务未完成时每 5 秒拉取一次）
function startPolling() {
  stopPolling()
  pollTimer = setInterval(async () => {
    if (task.value && isTerminal(task.value.status)) {
      stopPolling()
      return
    }
    await refreshProgress()
  }, 5000)
}

function stopPolling() {
  if (pollTimer) {
    clearInterval(pollTimer)
    pollTimer = null
  }
}

// 连接 WebSocket 接收进度推送
function connectWs() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  const url = `${protocol}//${window.location.host}/ws/tasks/${taskId}`
  try {
    ws = new WebSocket(url)
    ws.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data) as WsEvent
        handleWsEvent(msg)
      } catch {
        // 忽略非 JSON 消息
      }
    }
    ws.onerror = () => {
      // WebSocket 异常时静默，依赖轮询兜底
    }
  } catch {
    // WebSocket 不可用时静默，依赖轮询兜底
  }
}

// 处理 WebSocket 推送事件
function handleWsEvent(msg: WsEvent) {
  // 实时更新本地状态（避免等待轮询）
  if (task.value) {
    if (msg.status) task.value.status = msg.status
    if (typeof msg.progress === 'number') task.value.progress = msg.progress
    if (msg.error) task.value.error_msg = msg.error
  }
  // 阶段变化 / 完成 / 失败 时刷新结果与日志
  if (
    msg.event === 'stage_change' ||
    msg.event === 'done' ||
    msg.event === 'failed'
  ) {
    refreshProgress()
  }
  // 终态时停止轮询
  if (msg.event === 'done' || msg.event === 'failed') {
    stopPolling()
  }
}

// ============== 工具函数 ==============

// 格式化时间
function formatTime(t?: string): string {
  if (!t) return '-'
  return t.replace('T', ' ').slice(0, 19)
}

// 沙箱执行状态对应的标签类型
function runStatusTagType(status: string): 'success' | 'danger' | 'warning' | 'info' {
  switch (status) {
    case 'success':
      return 'success'
    case 'failed':
      return 'danger'
    case 'timeout':
      return 'warning'
    default:
      return 'info'
  }
}

// 执行结果状态标签类型（用于 validation 中的 apply_result 等）
function resultStatusTagType(status?: string): 'success' | 'danger' | 'warning' | 'info' {
  if (!status) return 'info'
  if (status === 'success' || status === 'passed') return 'success'
  if (status === 'failed' || status === 'error') return 'danger'
  if (status === 'timeout') return 'warning'
  return 'info'
}

// RunResult 是否存在
function hasRunResult(r?: RunResult): boolean {
  return !!r && (r.status !== undefined || r.exit_code !== undefined)
}

// 下载报告（将 Markdown 文本生成 Blob 下载为 .md 文件）
function handleDownloadReport() {
  if (!report.value) {
    ElMessage.warning('暂无报告内容可下载')
    return
  }
  const blob = new Blob([report.value], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `task-${taskId}-report.md`
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

// 手动刷新
function handleRefresh() {
  loadAll()
}

// ============== 生命周期 ==============

onMounted(() => {
  loadAll().then(() => {
    // 任务未完成时启动轮询
    if (task.value && !isTerminal(task.value.status)) {
      startPolling()
    }
  })
  connectWs()
})

onBeforeUnmount(() => {
  stopPolling()
  if (ws) {
    ws.close()
    ws = null
  }
})
</script>

<template>
  <div class="task-detail" v-loading="loading">
    <!-- 顶部信息 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">
            任务 #{{ taskId }}
            <span v-if="task" class="task-title-text">- {{ task.title || '未命名任务' }}</span>
          </span>
          <el-button size="small" :icon="Refresh" @click="handleRefresh">刷新</el-button>
        </div>
      </template>

      <el-descriptions v-if="task" :column="3" border size="small">
        <el-descriptions-item label="状态">{{ task.status }}</el-descriptions-item>
        <el-descriptions-item label="语言">{{ task.language || '-' }}</el-descriptions-item>
        <el-descriptions-item label="接入方式">{{ task.ingest_type }}</el-descriptions-item>
        <el-descriptions-item label="AI 提供商">{{ task.ai_provider || '-' }}</el-descriptions-item>
        <el-descriptions-item label="测试框架">{{ task.test_framework || '-' }}</el-descriptions-item>
        <el-descriptions-item label="进度">{{ task.progress }}%</el-descriptions-item>
        <el-descriptions-item label="创建时间">{{ formatTime(task.created_at) }}</el-descriptions-item>
        <el-descriptions-item label="更新时间">{{ formatTime(task.updated_at) }}</el-descriptions-item>
        <el-descriptions-item v-if="task.description" label="问题描述" :span="3">
          {{ task.description }}
        </el-descriptions-item>
        <el-descriptions-item v-if="task.log_snippet" label="报错日志" :span="3">
          <pre class="log-snippet">{{ task.log_snippet }}</pre>
        </el-descriptions-item>
        <el-descriptions-item v-if="task.error_msg" label="失败原因" :span="3">
          <span class="error-text">{{ task.error_msg }}</span>
        </el-descriptions-item>
      </el-descriptions>
    </el-card>

    <!-- 阶段进度 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">阶段进度</span></template>
      <StageProgress
        v-if="task"
        :status="task.status"
        :progress="task.progress"
      />
      <el-empty v-else description="暂无进度信息" :image-size="60" />
    </el-card>

    <!-- a. 问题分析 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">问题分析</span></template>
      <div v-if="analysis || structureText" class="analysis-box">
        <div v-if="analysis?.problem_summary" class="analysis-item">
          <div class="item-label">问题摘要</div>
          <div class="item-content">{{ analysis.problem_summary }}</div>
        </div>
        <div v-if="analysis?.problem_type" class="analysis-item">
          <div class="item-label">问题类型</div>
          <div class="item-content">
            <el-tag size="small">{{ analysis.problem_type }}</el-tag>
          </div>
        </div>
        <div v-if="analysis?.suspicious_files?.length" class="analysis-item">
          <div class="item-label">可疑文件</div>
          <div class="item-content">
            <el-tag
              v-for="f in analysis.suspicious_files"
              :key="f"
              size="small"
              class="file-tag"
            >
              {{ f }}
            </el-tag>
          </div>
        </div>
        <div v-if="structureText" class="analysis-item">
          <div class="item-label">项目结构</div>
          <div class="viewer-box">
            <pre>{{ structureText }}</pre>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无分析结果" :image-size="60" />
    </el-card>

    <!-- b. 复现步骤 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">复现步骤</span></template>
      <div v-if="reproduce" class="reproduce-box">
        <div v-if="reproduce.steps?.length" class="reproduce-section">
          <div class="item-label">复现步骤</div>
          <ol class="steps-list">
            <li v-for="(s, i) in reproduce.steps" :key="i">{{ s }}</li>
          </ol>
        </div>
        <div v-if="reproduce.trigger_condition" class="reproduce-section">
          <div class="item-label">触发条件</div>
          <div class="item-content">{{ reproduce.trigger_condition }}</div>
        </div>
        <div v-if="reproduce.expected" class="reproduce-section">
          <div class="item-label">预期结果</div>
          <div class="item-content expected">{{ reproduce.expected }}</div>
        </div>
        <div v-if="reproduce.actual" class="reproduce-section">
          <div class="item-label">实际结果</div>
          <div class="item-content actual">{{ reproduce.actual }}</div>
        </div>
      </div>
      <el-empty v-else description="暂无复现步骤" :image-size="60" />
    </el-card>

    <!-- c. 失败测试 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">失败测试</span></template>
      <div v-if="testCode || failingRun">
        <div v-if="testCode" class="test-section">
          <div v-if="testCode.test_file" class="test-meta">
            <span class="item-label">测试文件：</span>
            <code class="file-path">{{ testCode.test_file }}</code>
          </div>
          <div v-if="testCode.test_command" class="test-meta">
            <span class="item-label">测试命令：</span>
            <code class="file-path">{{ testCode.test_command }}</code>
          </div>
          <div v-if="testCode.test_code" class="viewer-box">
            <pre><code>{{ testCode.test_code }}</code></pre>
          </div>
        </div>
        <div v-if="failingRun" class="test-section">
          <div class="item-label">执行结果</div>
          <div class="run-meta">
            <el-tag :type="resultStatusTagType(failingRun.status)" size="small">
              {{ failingRun.status || '-' }}
            </el-tag>
            <span class="meta-text">退出码：{{ failingRun.exit_code ?? '-' }}</span>
          </div>
          <div v-if="failingRun.stdout" class="viewer-box">
            <div class="output-label">stdout</div>
            <pre>{{ failingRun.stdout }}</pre>
          </div>
          <div v-if="failingRun.stderr" class="viewer-box">
            <div class="output-label">stderr</div>
            <pre class="error-output">{{ failingRun.stderr }}</pre>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无失败测试" :image-size="60" />
    </el-card>

    <!-- d. 修复补丁 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">修复补丁</span></template>
      <div v-if="patch">
        <div v-if="patch.explanation" class="patch-explanation">
          <div class="item-label">补丁说明</div>
          <div class="item-content">{{ patch.explanation }}</div>
        </div>
        <div v-if="patch.changed_files?.length" class="patch-files">
          <div class="item-label">变更文件</div>
          <div class="item-content">
            <el-tag
              v-for="f in patch.changed_files"
              :key="f"
              size="small"
              class="file-tag"
            >
              {{ f }}
            </el-tag>
          </div>
        </div>
        <div v-if="patch.patch_diff" class="patch-diff">
          <div class="item-label">Diff</div>
          <DiffViewer :diff="patch.patch_diff" title="patch.diff" />
        </div>
      </div>
      <el-empty v-else description="暂无补丁内容" :image-size="60" />
    </el-card>

    <!-- e. 验证结果 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">验证结果</span></template>
      <div v-if="validation" class="validation-box">
        <div v-if="hasRunResult(validation.apply_result)" class="validation-item">
          <div class="item-label">补丁应用结果</div>
          <div class="run-meta">
            <el-tag :type="resultStatusTagType(validation.apply_result?.status)" size="small">
              {{ validation.apply_result?.status || '-' }}
            </el-tag>
            <span class="meta-text">退出码：{{ validation.apply_result?.exit_code ?? '-' }}</span>
          </div>
          <div v-if="validation.apply_result?.stderr" class="viewer-box">
            <pre class="error-output">{{ validation.apply_result.stderr }}</pre>
          </div>
        </div>
        <div v-if="hasRunResult(validation.patched_test_result)" class="validation-item">
          <div class="item-label">打补丁后测试结果</div>
          <div class="run-meta">
            <el-tag :type="resultStatusTagType(validation.patched_test_result?.status)" size="small">
              {{ validation.patched_test_result?.status || '-' }}
            </el-tag>
            <span class="meta-text">退出码：{{ validation.patched_test_result?.exit_code ?? '-' }}</span>
          </div>
        </div>
        <div v-if="hasRunResult(validation.regression_result)" class="validation-item">
          <div class="item-label">回归测试结果</div>
          <div class="run-meta">
            <el-tag :type="resultStatusTagType(validation.regression_result?.status)" size="small">
              {{ validation.regression_result?.status || '-' }}
            </el-tag>
            <span class="meta-text">退出码：{{ validation.regression_result?.exit_code ?? '-' }}</span>
          </div>
        </div>
      </div>
      <el-empty v-else description="暂无验证结果" :image-size="60" />
    </el-card>

    <!-- f. 沙箱执行日志 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">沙箱执行日志</span></template>
      <el-collapse v-if="runs.length" v-model="activeRunIds">
        <el-collapse-item
          v-for="run in runs"
          :key="run.id"
          :name="String(run.id)"
        >
          <template #title>
            <div class="run-row">
              <el-tag :type="runStatusTagType(run.status)" size="small">
                {{ run.status }}
              </el-tag>
              <span class="run-type">{{ run.run_type }}</span>
              <span class="run-meta-text">退出码：{{ run.exit_code ?? '-' }}</span>
              <span class="run-meta-text">耗时：{{ run.duration_ms ?? '-' }}ms</span>
              <span class="run-meta-text">{{ formatTime(run.started_at) }}</span>
            </div>
          </template>
          <div class="run-detail">
            <div v-if="run.stdout" class="viewer-box">
              <div class="output-label">stdout</div>
              <pre>{{ run.stdout }}</pre>
            </div>
            <div v-if="run.stderr" class="viewer-box">
              <div class="output-label">stderr</div>
              <pre class="error-output">{{ run.stderr }}</pre>
            </div>
            <div v-if="!run.stdout && !run.stderr" class="empty-output">
              无输出
            </div>
          </div>
        </el-collapse-item>
      </el-collapse>
      <el-empty v-else description="暂无执行日志" :image-size="60" />
    </el-card>

    <!-- g. 修复报告 -->
    <el-card shadow="never" class="section-card">
      <template #header>
        <div class="card-header">
          <span class="card-title">修复报告</span>
          <el-button
            v-if="report"
            size="small"
            type="primary"
            :icon="Download"
            @click="handleDownloadReport"
          >
            下载报告
          </el-button>
        </div>
      </template>
      <MarkdownViewer :content="report" />
    </el-card>
  </div>
</template>

<style scoped>
.task-detail {
  max-width: 1100px;
  margin: 0 auto;
}

.card-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
}

.card-title {
  font-size: 16px;
  font-weight: 600;
}

.task-title-text {
  font-weight: 400;
  color: #606266;
  font-size: 14px;
}

.error-text {
  color: #f56c6c;
}

.log-snippet {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: Consolas, Monaco, 'Courier New', monospace;
  font-size: 13px;
}

.viewer-box pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: Consolas, Monaco, 'Courier New', monospace;
  font-size: 13px;
}

.viewer-box pre code {
  font-family: inherit;
}

.analysis-box,
.reproduce-box,
.validation-box {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.analysis-item,
.reproduce-section,
.validation-item,
.patch-explanation,
.patch-files,
.test-section {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.item-label {
  font-weight: 600;
  color: #303133;
  font-size: 13px;
}

.item-content {
  color: #606266;
  font-size: 14px;
  line-height: 1.6;
}

.file-tag {
  margin: 2px 6px 2px 0;
}

.steps-list {
  margin: 0;
  padding-left: 20px;
  color: #606266;
  line-height: 1.8;
}

.expected {
  color: #67c23a;
}

.actual {
  color: #f56c6c;
}

.test-meta {
  margin-bottom: 8px;
  font-size: 13px;
}

.file-path {
  background: #f6f8fa;
  padding: 2px 6px;
  border-radius: 3px;
  font-family: Consolas, Monaco, 'Courier New', monospace;
  font-size: 12px;
  color: #303133;
}

.run-meta {
  display: flex;
  align-items: center;
  gap: 12px;
  margin: 6px 0;
}

.meta-text {
  font-size: 13px;
  color: #606266;
}

.output-label {
  font-size: 12px;
  color: #909399;
  margin-bottom: 4px;
  font-weight: 600;
}

.error-output {
  color: #f56c6c;
}

.run-row {
  display: flex;
  align-items: center;
  gap: 12px;
  width: 100%;
  font-size: 13px;
}

.run-type {
  font-weight: 600;
  color: #303133;
}

.run-meta-text {
  color: #909399;
  font-size: 12px;
}

.run-detail {
  padding-top: 8px;
}

.empty-output {
  color: #909399;
  font-size: 13px;
  padding: 8px 0;
}

.patch-diff {
  margin-top: 8px;
}
</style>
