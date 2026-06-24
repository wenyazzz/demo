<script setup lang="ts">
// 配置页：AI 提供商列表展示 + 配置表单（key=value 形式存储）
// 后端 GET /api/settings 返回 SettingOut[]，PUT /api/settings/{key} body { value }
// API Key 等通过 settings 表存储，后端实际读 key 从环境变量，这里配置的是数据库覆盖（MVP 简化）
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { getProviders, getSettings, updateSetting } from '@/api/task'
import type { ProviderInfo, SettingOut } from '@/types/task'

const loading = ref(false)
const saving = ref(false)

// AI 提供商列表（从后端拉取）
const providers = ref<ProviderInfo[]>([])

// 配置表单（扁平 key=value 结构，便于逐项 PUT 更新）
const form = reactive({
  // 默认 AI 提供商
  default_ai_provider: '',
  // 各提供商 API Key（key 形如 deepseek_api_key）
  deepseek_api_key: '',
  qwen_api_key: '',
  openai_api_key: '',
  claude_api_key: '',
  // 各提供商模型（key 形如 deepseek_model）
  deepseek_model: '',
  qwen_model: '',
  openai_model: '',
  claude_model: '',
  // 沙箱资源限制
  sandbox_cpu_limit: '1',
  sandbox_mem_limit_mb: '512',
  sandbox_timeout_sec: '180',
  // 其他限制
  max_upload_size_mb: '50',
  git_clone_timeout: '120'
})

// 提供商配置项定义（用于渲染表单 + 生成 settings key）
const providerFields: { name: string; label: string }[] = [
  { name: 'deepseek', label: 'DeepSeek（国产，主）' },
  { name: 'qwen', label: '通义千问 Qwen（国产，主）' },
  { name: 'openai', label: 'OpenAI（备选）' },
  { name: 'claude', label: 'Claude（备选）' }
]

// 数字类型字段集合（保存时校验为数字字符串）
const numericFields = new Set([
  'sandbox_cpu_limit',
  'sandbox_mem_limit_mb',
  'sandbox_timeout_sec',
  'max_upload_size_mb',
  'git_clone_timeout'
])

// 默认值映射（首次加载时若后端无对应 key 则使用）
const defaultValues: Record<string, string> = {
  default_ai_provider: 'deepseek',
  deepseek_model: 'deepseek-chat',
  qwen_model: 'qwen-plus',
  openai_model: 'gpt-4o',
  claude_model: 'claude-3-5-sonnet',
  sandbox_cpu_limit: '1',
  sandbox_mem_limit_mb: '512',
  sandbox_timeout_sec: '180',
  max_upload_size_mb: '50',
  git_clone_timeout: '120'
}

// 拉取 AI 提供商列表
async function loadProviders() {
  try {
    providers.value = (await getProviders()) ?? []
  } catch {
    // 错误已在拦截器中提示
  }
}

// 拉取系统配置（SettingOut[] -> 表单）
async function loadSettings() {
  loading.value = true
  try {
    const list: SettingOut[] = await getSettings()
    // 构建 key -> value 映射
    const map: Record<string, string> = {}
    list.forEach((s) => {
      if (s && s.key) map[s.key] = s.value
    })
    // 将后端返回的 key 填入表单对应字段
    Object.keys(form).forEach((key) => {
      if (map[key] !== undefined) {
        ;(form as Record<string, string>)[key] = map[key]
      } else if (defaultValues[key] !== undefined) {
        ;(form as Record<string, string>)[key] = defaultValues[key]
      }
    })
    // 默认提供商兜底
    if (!form.default_ai_provider && providers.value.length) {
      const configured = providers.value.find((p) => p.configured)
      form.default_ai_provider = (configured ?? providers.value[0])?.name ?? ''
    }
  } catch {
    // 错误已在拦截器中提示
  } finally {
    loading.value = false
  }
}

// 保存配置：逐项调用 PUT /api/settings/{key}
async function handleSave() {
  saving.value = true
  try {
    const keys = Object.keys(form)
    const tasks = keys.map((key) => {
      const value = (form as Record<string, string>)[key]
      // 数字字段校验
      if (numericFields.has(key)) {
        const num = Number(value)
        if (Number.isNaN(num)) {
          return Promise.reject(new Error(`${key} 必须是数字`))
        }
      }
      return updateSetting(key, String(value ?? ''))
    })
    await Promise.all(tasks)
    ElMessage.success('配置已保存')
  } catch (e) {
    // 部分项保存失败时提示
    const msg = e instanceof Error ? e.message : '保存失败'
    ElMessage.error(msg)
  } finally {
    saving.value = false
  }
}

// 是否已配置标签类型
function configuredTagType(configured: boolean): 'success' | 'info' {
  return configured ? 'success' : 'info'
}

onMounted(() => {
  loadProviders()
  loadSettings()
})
</script>

<template>
  <div class="settings-page" v-loading="loading">
    <!-- AI 提供商列表 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">AI 提供商</span></template>
      <el-table v-if="providers.length" :data="providers" border size="small">
        <el-table-column prop="name" label="名称" min-width="140" />
        <el-table-column prop="default_model" label="默认模型" min-width="180">
          <template #default="{ row }">{{ row.default_model || '-' }}</template>
        </el-table-column>
        <el-table-column label="是否已配置" width="120">
          <template #default="{ row }">
            <el-tag :type="configuredTagType(row.configured)" size="small">
              {{ row.configured ? '已配置' : '未配置' }}
            </el-tag>
          </template>
        </el-table-column>
      </el-table>
      <el-empty v-else description="暂无提供商信息" :image-size="60" />
    </el-card>

    <!-- AI 提供商配置 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">AI 提供商配置</span></template>

      <el-form :model="form" label-width="180px">
        <el-form-item label="默认提供商">
          <el-select v-model="form.default_ai_provider" style="width: 240px" placeholder="选择默认提供商">
            <el-option
              v-for="p in providers"
              :key="p.name"
              :label="`${p.name}${p.configured ? '' : '（未配置）'}`"
              :value="p.name"
            />
            <!-- 后端未返回提供商时兜底，允许手动输入已知的 4 个 -->
            <el-option
              v-for="p in providerFields.filter((pf) => !providers.some((x) => x.name === pf.name))"
              :key="p.name"
              :label="p.label"
              :value="p.name"
            />
          </el-select>
        </el-form-item>

        <el-divider content-position="left">各提供商 API Key 与模型</el-divider>

        <el-form-item
          v-for="p in providerFields"
          :key="p.name"
          :label="p.label"
        >
          <el-input
            v-model="form[`${p.name}_api_key` as keyof typeof form]"
            placeholder="API Key"
            show-password
            style="width: 320px; margin-right: 12px"
          />
          <el-input
            v-model="form[`${p.name}_model` as keyof typeof form]"
            placeholder="模型名"
            style="width: 220px"
          />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 沙箱资源限制 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">沙箱资源限制</span></template>

      <el-form :model="form" label-width="180px">
        <el-form-item label="CPU 核数">
          <el-input-number
            :model-value="Number(form.sandbox_cpu_limit)"
            :min="1"
            :max="8"
            @update:model-value="(v: number | undefined) => (form.sandbox_cpu_limit = String(v ?? 1))"
          />
        </el-form-item>
        <el-form-item label="内存上限 (MB)">
          <el-input-number
            :model-value="Number(form.sandbox_mem_limit_mb)"
            :min="128"
            :max="4096"
            :step="128"
            @update:model-value="(v: number | undefined) => (form.sandbox_mem_limit_mb = String(v ?? 512))"
          />
        </el-form-item>
        <el-form-item label="执行超时 (秒)">
          <el-input-number
            :model-value="Number(form.sandbox_timeout_sec)"
            :min="30"
            :max="1800"
            :step="30"
            @update:model-value="(v: number | undefined) => (form.sandbox_timeout_sec = String(v ?? 180))"
          />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 其他限制 -->
    <el-card shadow="never" class="section-card">
      <template #header><span class="card-title">其他限制</span></template>

      <el-form :model="form" label-width="180px">
        <el-form-item label="上传大小上限 (MB)">
          <el-input-number
            :model-value="Number(form.max_upload_size_mb)"
            :min="1"
            :max="200"
            @update:model-value="(v: number | undefined) => (form.max_upload_size_mb = String(v ?? 50))"
          />
        </el-form-item>
        <el-form-item label="Git 克隆超时 (秒)">
          <el-input-number
            :model-value="Number(form.git_clone_timeout)"
            :min="30"
            :max="600"
            :step="30"
            @update:model-value="(v: number | undefined) => (form.git_clone_timeout = String(v ?? 120))"
          />
        </el-form-item>
      </el-form>
    </el-card>

    <!-- 保存按钮 -->
    <div class="save-bar">
      <el-button type="primary" :loading="saving" @click="handleSave">保存配置</el-button>
    </div>
  </div>
</template>

<style scoped>
.settings-page {
  max-width: 900px;
  margin: 0 auto;
}

.card-title {
  font-size: 16px;
  font-weight: 600;
}

.save-bar {
  text-align: center;
  padding: 16px 0;
}
</style>
