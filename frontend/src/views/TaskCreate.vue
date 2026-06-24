<script setup lang="ts">
// 任务创建页：表单 - 描述/日志/接入方式/文件上传/Git/片段/AI 提供商
// 提交统一走 multipart/form-data（POST /api/tasks），适配后端
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage, type UploadFile, type UploadRawFile } from 'element-plus'
import { UploadFilled } from '@element-plus/icons-vue'
import { useTaskStore } from '@/stores/task'
import { getProviders } from '@/api/task'
import type { IngestType, Language, ProviderInfo } from '@/types/task'

const router = useRouter()
const taskStore = useTaskStore()

// 表单数据
const form = reactive({
  description: '',
  log_snippet: '',
  ingest_type: 'zip' as IngestType,
  // zip 上传
  file: null as File | null,
  // git 接入
  git_url: '',
  git_branch: '',
  // 片段接入
  snippet: '',
  snippet_lang: 'python' as Language,
  // AI 提供商
  ai_provider: '' as string
})

const submitting = ref(false)
// AI 提供商列表（从后端拉取）
const providers = ref<ProviderInfo[]>([])

// 接入方式选项
const ingestOptions = [
  { label: 'ZIP 上传', value: 'zip' as IngestType },
  { label: 'Git 仓库', value: 'git' as IngestType },
  { label: '代码片段', value: 'snippet' as IngestType }
]

// 片段语言选项
const langOptions = [
  { label: 'Python', value: 'python' },
  { label: 'JavaScript', value: 'javascript' },
  { label: 'TypeScript', value: 'typescript' }
]

// 上传大小上限（50MB）
const MAX_UPLOAD_SIZE = 50 * 1024 * 1024

// 拉取 AI 提供商列表
async function loadProviders() {
  try {
    const list = await getProviders()
    providers.value = list ?? []
    // 默认选中第一个已配置的提供商，否则选第一个
    const configured = list.find((p) => p.configured)
    form.ai_provider = (configured ?? list[0])?.name ?? ''
  } catch {
    // 错误已在拦截器中提示
  }
}

// 上传前校验：仅 .zip，且大小 < 50MB
function beforeUpload(file: UploadRawFile): boolean {
  const isZip = file.name.toLowerCase().endsWith('.zip')
  if (!isZip) {
    ElMessage.warning('仅支持 .zip 文件')
    return false
  }
  if (file.size > MAX_UPLOAD_SIZE) {
    ElMessage.warning('文件大小不能超过 50MB')
    return false
  }
  return true
}

// 上传文件变化处理（手动模式）
function handleUploadChange(file: UploadFile) {
  if (file.raw) {
    // 复用 beforeUpload 校验逻辑
    if (!beforeUpload(file.raw)) {
      form.file = null
      return
    }
    form.file = file.raw
  }
}

function handleUploadRemove() {
  form.file = null
}

// 构造 FormData（所有接入方式统一走 multipart）
function buildFormData(): FormData {
  const fd = new FormData()
  fd.append('description', form.description)
  if (form.log_snippet) fd.append('log_snippet', form.log_snippet)
  fd.append('ingest_type', form.ingest_type)
  if (form.ai_provider) fd.append('ai_provider', form.ai_provider)

  if (form.ingest_type === 'zip') {
    if (form.file) fd.append('file', form.file)
  } else if (form.ingest_type === 'git') {
    if (form.git_url) fd.append('git_url', form.git_url)
    if (form.git_branch) fd.append('git_branch', form.git_branch)
  } else if (form.ingest_type === 'snippet') {
    if (form.snippet) fd.append('snippet', form.snippet)
    if (form.snippet_lang) {
      fd.append('snippet_lang', form.snippet_lang)
      fd.append('language', form.snippet_lang)
    }
  }
  return fd
}

// 提交表单
async function handleSubmit() {
  if (!form.description.trim()) {
    ElMessage.warning('请填写问题描述')
    return
  }

  // 接入方式相关校验
  if (form.ingest_type === 'zip' && !form.file) {
    ElMessage.warning('请上传 ZIP 文件')
    return
  }
  if (form.ingest_type === 'git' && !form.git_url.trim()) {
    ElMessage.warning('请填写 Git 仓库地址')
    return
  }
  if (form.ingest_type === 'snippet' && !form.snippet.trim()) {
    ElMessage.warning('请粘贴代码片段')
    return
  }

  submitting.value = true
  try {
    const formData = buildFormData()
    const res = await taskStore.createTaskWithFile(formData)
    ElMessage.success('任务创建成功')
    router.push(`/tasks/${res.id}`)
  } catch {
    // 错误已在拦截器中提示
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  loadProviders()
})
</script>

<template>
  <div class="task-create">
    <el-card shadow="never">
      <template #header>
        <span class="card-title">创建修复任务</span>
      </template>

      <el-form :model="form" label-width="120px" label-position="right">
        <!-- 问题描述 -->
        <el-form-item label="问题描述" required>
          <el-input
            v-model="form.description"
            type="textarea"
            :rows="4"
            placeholder="请用自然语言描述你遇到的问题，例如：点击提交按钮没反应"
          />
        </el-form-item>

        <!-- 报错日志 -->
        <el-form-item label="报错日志">
          <el-input
            v-model="form.log_snippet"
            type="textarea"
            :rows="4"
            placeholder="粘贴报错堆栈或日志（可选）"
          />
        </el-form-item>

        <!-- 接入方式 -->
        <el-form-item label="代码接入方式" required>
          <el-radio-group v-model="form.ingest_type">
            <el-radio v-for="opt in ingestOptions" :key="opt.value" :value="opt.value">
              {{ opt.label }}
            </el-radio>
          </el-radio-group>
        </el-form-item>

        <!-- 条件渲染：ZIP 上传 -->
        <el-form-item v-if="form.ingest_type === 'zip'" label="上传 ZIP">
          <el-upload
            drag
            :auto-upload="false"
            :limit="1"
            accept=".zip"
            :before-upload="beforeUpload"
            :on-change="handleUploadChange"
            :on-remove="handleUploadRemove"
          >
            <el-icon class="el-icon--upload"><UploadFilled /></el-icon>
            <div class="el-upload__text">将 ZIP 文件拖到此处，或<em>点击上传</em></div>
            <template #tip>
              <div class="el-upload__tip">仅支持 .zip 文件，大小不超过 50MB</div>
            </template>
          </el-upload>
        </el-form-item>

        <!-- 条件渲染：Git 仓库 -->
        <template v-else-if="form.ingest_type === 'git'">
          <el-form-item label="Git 仓库地址" required>
            <el-input
              v-model="form.git_url"
              placeholder="https://github.com/your/repo.git"
            />
          </el-form-item>
          <el-form-item label="分支">
            <el-input
              v-model="form.git_branch"
              placeholder="默认主分支，可指定分支或 Commit"
            />
          </el-form-item>
        </template>

        <!-- 条件渲染：代码片段 -->
        <template v-else-if="form.ingest_type === 'snippet'">
          <el-form-item label="片段语言" required>
            <el-select v-model="form.snippet_lang" placeholder="选择语言" style="width: 220px">
              <el-option
                v-for="opt in langOptions"
                :key="opt.value"
                :label="opt.label"
                :value="opt.value"
              />
            </el-select>
          </el-form-item>
          <el-form-item label="代码片段" required>
            <el-input
              v-model="form.snippet"
              type="textarea"
              :rows="8"
              placeholder="粘贴单文件或代码片段"
            />
          </el-form-item>
        </template>

        <!-- AI 提供商 -->
        <el-form-item label="AI 提供商">
          <el-select
            v-model="form.ai_provider"
            placeholder="选择 AI 提供商"
            style="width: 320px"
          >
            <el-option
              v-for="p in providers"
              :key="p.name"
              :label="`${p.name}${p.configured ? '' : '（未配置）'}`"
              :value="p.name"
            />
          </el-select>
        </el-form-item>

        <!-- 提交按钮 -->
        <el-form-item>
          <el-button type="primary" :loading="submitting" @click="handleSubmit">
            创建任务
          </el-button>
        </el-form-item>
      </el-form>
    </el-card>
  </div>
</template>

<style scoped>
.task-create {
  max-width: 900px;
  margin: 0 auto;
}

.card-title {
  font-size: 16px;
  font-weight: 600;
}
</style>
