<script setup lang="ts">
import { computed, onActivated, onMounted, ref } from 'vue'
import { useApiBase } from '@/composables/useApiBase'
import { fetchSessionInit } from '@/composables/sessionInit'
import { pickDomFromFiles, type UploadManifest } from '@/lib/userWorkspace'

defineOptions({ name: 'GeneticAnalysisView' })

type BlupRow = {
  rank: number
  clone: string
  n_obs: number
  blup: number
  value: string
}

const { api, apiRootHint } = useApiBase()

const currentStep = ref(0)
const trait = ref('树高')
const modelType = ref('线性混合模型')
const fixedEffect = ref('重复')
const selectionIntensity = ref(10)
const analysisLog = ref<string[]>([])
const progress = ref(0)
const topN = ref(20)
const running = ref(false)
const errorMsg = ref('')
const apiStatus = ref<'unknown' | 'ok' | 'error'>('unknown')
const userDataDir = ref<string | null>(null)
const currentDom = ref('')
const datasetHint = ref('')

const heritability = ref('0.000')
const heritabilityDesc = ref('遗传控制程度: 未分析')
const geneticGain = ref('0.00%')
const geneticGainDesc = ref('选择效果: 未分析')
const response = ref('0.000')
const responseDesc = ref('育种进展: 未分析')

const geneticVar = ref('0.0%')
const envVar = ref('0.0%')
const residualVar = ref('0.0%')

const meanBV = ref('0.000')
const stdBV = ref('0.000')
const maxBV = ref('0.000')
const minBV = ref('0.000')

const breedingTable = ref<BlupRow[]>([])
const blupHistogram = ref<Array<{ left: number; right: number; n: number }>>([])
const histYMax = ref(1)

const traits = ['树高', '冠幅', '树冠面积', '体积']
const modelTypes = ['线性混合模型']
const fixedEffects = ['重复']

function fmt(v: number | null | undefined, digits = 3): string {
  if (v == null || Number.isNaN(v)) return '—'
  return Number(v).toFixed(digits)
}

function buildHistogram(values: number[], bins = 12) {
  if (!values.length) return []
  const min = Math.min(...values)
  const max = Math.max(...values)
  if (Math.abs(max - min) < 1e-12) return [{ left: min, right: max, n: values.length }]
  const step = (max - min) / bins
  const arr = Array.from({ length: bins }, (_, i) => ({
    left: min + i * step,
    right: i === bins - 1 ? max : min + (i + 1) * step,
    n: 0,
  }))
  for (const v of values) {
    let idx = Math.floor((v - min) / step)
    if (idx < 0) idx = 0
    if (idx >= bins) idx = bins - 1
    arr[idx]!.n += 1
  }
  return arr
}

async function checkHealth() {
  try {
    const r = await fetch(api('/health'), { credentials: 'include' })
    apiStatus.value = r.ok ? 'ok' : 'error'
    return r.ok
  } catch {
    apiStatus.value = 'error'
    return false
  }
}

async function hydrateSession() {
  const out = await fetchSessionInit(api)
  if (!out.ok) throw new Error(out.detail)
  const dd = out.data.data_dir
  userDataDir.value = typeof dd === 'string' ? dd : null

  const fr = await fetch(api('/api/user/files'), { credentials: 'include' })
  if (!fr.ok) throw new Error('读取用户文件列表失败')
  const fj = (await fr.json().catch(() => ({}))) as {
    files?: string[]
    upload_manifest?: UploadManifest
  }
  const files = Array.isArray(fj.files) ? fj.files : []
  currentDom.value = pickDomFromFiles(files, fj.upload_manifest) ?? ''

  if (!currentDom.value || !userDataDir.value) {
    datasetHint.value = '请先在数据管理页上传 DOM 与经纬度 CSV，并完成树木分割'
    return
  }

  const p = new URLSearchParams()
  p.set('dom_filename', currentDom.value)
  p.set('data_dir', userDataDir.value)
  const dr = await fetch(api(`/api/genetic/dataset?${p.toString()}`), { credentials: 'include' })
  const dj = (await dr.json().catch(() => ({}))) as {
    detail?: string
    matched?: number
    clone_count?: number
    ready?: boolean
    trait_counts?: Record<string, number>
  }
  if (!dr.ok) {
    datasetHint.value = typeof dj.detail === 'string' ? dj.detail : '无法读取遗传分析数据集'
    return
  }
  const tc = dj.trait_counts || {}
  datasetHint.value = `DOM: ${currentDom.value}；已匹配无性系单木 ${dj.matched ?? 0} 株 / ${dj.clone_count ?? 0} 个无性系；树高可用 ${tc['树高'] ?? 0}`
}

async function runAnalysis() {
  errorMsg.value = ''
  analysisLog.value = []
  progress.value = 0
  if (!currentDom.value.trim()) {
    errorMsg.value = '未找到 DOM，请先上传并完成分割'
    return
  }
  if (!userDataDir.value) {
    errorMsg.value = '会话无效，请回到数据管理页建立会话'
    return
  }

  running.value = true
  analysisLog.value = ['正在请求遗传分析…']
  progress.value = 15
  try {
    const r = await fetch(api('/api/genetic/run'), {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        dom_filename: currentDom.value.trim(),
        data_dir: userDataDir.value,
        trait: trait.value,
        selection_intensity: selectionIntensity.value,
      }),
    })
    const data = (await r.json().catch(() => ({}))) as {
      detail?: string | { msg?: string }
      log?: string[]
      heritability_display?: string
      heritability?: number
      heritability_desc?: string
      genetic_gain_display?: string
      genetic_gain_desc?: string
      response_display?: string
      response_desc?: string
      genetic_var_pct?: number
      env_var_pct?: number
      residual_var_pct?: number
      bv_stats?: { mean?: number; std?: number; max?: number; min?: number }
      blup_table?: Array<{ rank: number; clone: string; n_obs: number; blup: number }>
    }
    if (!r.ok) {
      const detail =
        typeof data.detail === 'string'
          ? data.detail
          : data.detail && typeof data.detail === 'object'
            ? JSON.stringify(data.detail)
            : r.statusText
      throw new Error(detail)
    }

    const logs = Array.isArray(data.log) ? data.log : []
    analysisLog.value = logs.length ? logs : ['分析完成']
    progress.value = 100

    heritability.value = data.heritability_display ?? fmt(data.heritability, 3)
    heritabilityDesc.value = data.heritability_desc ?? ''
    geneticGain.value = data.genetic_gain_display ?? '0.00%'
    geneticGainDesc.value = data.genetic_gain_desc ?? ''
    response.value = data.response_display ?? '0.000'
    responseDesc.value = data.response_desc ?? ''

    geneticVar.value = `${fmt(data.genetic_var_pct, 1)}%`
    envVar.value = `${fmt(data.env_var_pct, 1)}%`
    residualVar.value = `${fmt(data.residual_var_pct, 1)}%`

    const bv = data.bv_stats || {}
    meanBV.value = fmt(bv.mean)
    stdBV.value = fmt(bv.std)
    maxBV.value = fmt(bv.max)
    minBV.value = fmt(bv.min)

    const table = Array.isArray(data.blup_table) ? data.blup_table : []
    breedingTable.value = table.map((row) => ({
      rank: row.rank,
      clone: String(row.clone),
      n_obs: row.n_obs,
      blup: row.blup,
      value: fmt(row.blup, 4),
    }))

    const vals = breedingTable.value.map((r) => r.blup)
    const bins = buildHistogram(vals, 12)
    blupHistogram.value = bins
    histYMax.value = bins.length ? Math.max(...bins.map((b) => b.n), 1) : 1

    currentStep.value = 2
  } catch (e) {
    errorMsg.value = e instanceof Error ? e.message : String(e)
    analysisLog.value.push(`错误: ${errorMsg.value}`)
    progress.value = 0
  } finally {
    running.value = false
  }
}

function exportBlupCsv() {
  const rows = displayBreeding.value
  if (!rows.length) return
  const lines = ['rank,clone,n_obs,blup']
  for (const r of breedingTable.value) {
    lines.push(`${r.rank},${r.clone},${r.n_obs},${r.blup}`)
  }
  const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = `blup_${trait.value}.csv`
  a.click()
  URL.revokeObjectURL(url)
}

const displayBreeding = computed(() => {
  const n = Math.max(1, Math.min(100, topN.value || 20))
  return breedingTable.value.slice(0, n)
})

const varianceBarStyle = computed(() => {
  const g = Math.max(0, parseFloat(geneticVar.value) || 0)
  const e = Math.max(0, parseFloat(envVar.value) || 0)
  const r = Math.max(0, parseFloat(residualVar.value) || 0)
  const sum = g + e + r || 1
  return {
    genetic: `${(g / sum) * 100}%`,
    env: `${(e / sum) * 100}%`,
    residual: `${(r / sum) * 100}%`,
  }
})

async function initPage() {
  errorMsg.value = ''
  await checkHealth()
  if (apiStatus.value !== 'ok') return
  try {
    await hydrateSession()
  } catch (e) {
    errorMsg.value = e instanceof Error ? e.message : String(e)
  }
}

onMounted(() => {
  void initPage()
})
onActivated(() => {
  void initPage()
})
</script>

<template>
  <div class="page">
    <h1 class="page-title">🧬 遗传分析</h1>
    <p class="hint">模型固定为线性混合模型：y ~ (1|Clone) + Numb（重复为固定效应）</p>
    <p class="hint" v-if="apiStatus !== 'ok'">API 未就绪（{{ apiRootHint }}）</p>
    <p class="hint" v-else>{{ datasetHint }}</p>
    <p v-if="errorMsg" class="error">{{ errorMsg }}</p>

    <div class="tabs-header">
      <button
        type="button"
        :class="['tab-btn', currentStep === 0 && 'active']"
        @click="currentStep = 0"
      >
        步骤1: 模型设置
      </button>
      <button
        type="button"
        :class="['tab-btn', currentStep === 1 && 'active']"
        @click="currentStep = 1"
      >
        步骤2: 运行分析
      </button>
      <button
        type="button"
        :class="['tab-btn', currentStep === 2 && 'active']"
        @click="currentStep = 2"
      >
        步骤3: 查看结果
      </button>
    </div>

    <div v-show="currentStep === 0" class="tab-panel">
      <div class="form-grid">
        <label>选择性状:</label>
        <select v-model="trait" class="input">
          <option v-for="t in traits" :key="t" :value="t">{{ t }}</option>
        </select>
        <label>遗传模型:</label>
        <select v-model="modelType" class="input" disabled>
          <option v-for="m in modelTypes" :key="m" :value="m">{{ m }}</option>
        </select>
        <label>固定效应:</label>
        <select v-model="fixedEffect" class="input" disabled>
          <option v-for="f in fixedEffects" :key="f" :value="f">{{ f }}</option>
        </select>
        <label>选择强度(%):</label>
        <input v-model.number="selectionIntensity" type="range" min="1" max="30" class="slider" />
        <span class="slider-value">{{ selectionIntensity }}%</span>
      </div>
    </div>

    <div v-show="currentStep === 1" class="tab-panel">
      <p class="mb">点击开始按钮运行遗传分析:</p>
      <button type="button" class="btn" :disabled="running || apiStatus !== 'ok'" @click="runAnalysis">
        {{ running ? '分析中…' : '开始分析' }}
      </button>
      <div class="progress-wrap">
        <progress :value="progress" max="100" class="progress-bar" />
      </div>
      <div class="log-box">
        <div v-for="(line, i) in analysisLog" :key="i">{{ line }}</div>
      </div>
    </div>

    <div v-show="currentStep === 2" class="tab-panel">
      <div class="cards-row">
        <div class="card card-green">
          <h3>遗传力估计</h3>
          <p class="card-value">{{ heritability }}</p>
          <p class="card-desc">{{ heritabilityDesc }}</p>
        </div>
        <div class="card card-orange">
          <h3>遗传增益预测</h3>
          <p class="card-value">{{ geneticGain }}</p>
          <p class="card-desc">{{ geneticGainDesc }}</p>
        </div>
        <div class="card card-blue">
          <h3>选择响应</h3>
          <p class="card-value">{{ response }}</p>
          <p class="card-desc">{{ responseDesc }}</p>
        </div>
      </div>

      <section class="group">
        <h2>方差组分分析</h2>
        <div class="variance-row">
          <div class="variance-labels">
            <p class="color-green">遗传方差: {{ geneticVar }}</p>
            <p class="color-orange">环境方差: {{ envVar }}</p>
            <p class="color-blue">残差方差: {{ residualVar }}</p>
          </div>
          <div class="var-bar" title="方差组分">
            <div class="var-seg genetic" :style="{ width: varianceBarStyle.genetic }" />
            <div class="var-seg env" :style="{ width: varianceBarStyle.env }" />
            <div class="var-seg residual" :style="{ width: varianceBarStyle.residual }" />
          </div>
        </div>
      </section>

      <div class="breeding-row">
        <section class="group half">
          <h2>育种值统计</h2>
          <div class="form-grid compact">
            <span>平均育种值:</span><span>{{ meanBV }}</span>
            <span>育种值标准差:</span><span>{{ stdBV }}</span>
            <span>最大育种值:</span><span>{{ maxBV }}</span>
            <span>最小育种值:</span><span>{{ minBV }}</span>
          </div>
        </section>
        <section class="group half">
          <h2>育种值分布</h2>
          <div v-if="blupHistogram.length" class="hist-bars">
            <div
              v-for="(b, idx) in blupHistogram"
              :key="idx"
              class="hist-col"
              :title="`${b.left.toFixed(3)} ~ ${b.right.toFixed(3)}: ${b.n}`"
            >
              <div class="hist-bar" :style="{ height: `${(b.n / histYMax) * 100}px` }" />
            </div>
          </div>
          <div v-else class="placeholder">运行分析后显示 BLUP 直方图</div>
        </section>
      </div>

      <section class="group">
        <div class="table-control">
          <span>显示前</span>
          <input v-model.number="topN" type="number" min="10" max="100" class="input narrow" />
          <span>个无性系</span>
          <button type="button" class="btn small" :disabled="!breedingTable.length" @click="exportBlupCsv">
            导出育种值
          </button>
        </div>
        <table class="data-table">
          <thead>
            <tr>
              <th>排名</th>
              <th>无性系</th>
              <th>观测数</th>
              <th>育种值(BLUP)</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in displayBreeding" :key="row.clone">
              <td>{{ row.rank }}</td>
              <td>{{ row.clone }}</td>
              <td>{{ row.n_obs }}</td>
              <td>{{ row.value }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>
  </div>
</template>

<style scoped>
.page-title {
  font-size: 1.25rem;
  font-weight: bold;
  margin-bottom: 0.5rem;
}

.hint {
  color: #aaa;
  font-size: 0.85rem;
  margin: 0.25rem 0 0.5rem;
}

.error {
  color: #f44336;
  font-size: 0.9rem;
  margin-bottom: 0.5rem;
}

.tabs-header {
  display: flex;
  gap: 2px;
  margin-bottom: 1rem;
}

.tab-btn {
  padding: 8px 15px;
  background: #4a5b7c;
  color: #fff;
  border: none;
  cursor: pointer;
}

.tab-btn.active {
  background: #5a6b8c;
}

.tab-panel {
  background: #3c3f41;
  border: 1px solid #555;
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 1rem;
}

.form-grid {
  display: grid;
  grid-template-columns: 120px 1fr;
  gap: 0.5rem 1rem;
  align-items: center;
}

.form-grid.compact {
  grid-template-columns: 1fr auto;
}

.input {
  padding: 6px 10px;
  background: #2b2b2b;
  border: 1px solid #555;
  border-radius: 4px;
  color: #fff;
}

.input:disabled {
  opacity: 0.85;
  cursor: not-allowed;
}

.input.narrow {
  width: 60px;
}

.slider {
  max-width: 200px;
}

.slider-value {
  grid-column: 2;
}

.mb {
  margin-bottom: 0.75rem;
}

.btn {
  padding: 8px 15px;
  background: #4a5b7c;
  color: #fff;
  border: none;
  border-radius: 4px;
  font-weight: bold;
  cursor: pointer;
  margin-bottom: 0.5rem;
}

.btn:hover:not(:disabled) {
  background: #5a6b8c;
}

.btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

.btn.small {
  padding: 4px 10px;
  font-size: 0.9rem;
  margin-bottom: 0;
}

.progress-wrap {
  margin-bottom: 0.5rem;
}

.progress-bar {
  width: 100%;
  height: 20px;
  accent-color: #4a5b7c;
}

.log-box {
  margin-top: 0.5rem;
  padding: 0.75rem;
  background: #2b2b2b;
  border: 1px solid #555;
  border-radius: 4px;
  min-height: 120px;
  font-family: monospace;
  font-size: 0.85rem;
}

.cards-row {
  display: flex;
  gap: 1rem;
  margin-bottom: 1rem;
  flex-wrap: wrap;
}

.card {
  flex: 1;
  min-width: 160px;
  padding: 1rem;
  border-radius: 8px;
  border: 1px solid #555;
}

.card h3 {
  font-size: 0.9rem;
  margin-bottom: 0.5rem;
}

.card-value {
  font-size: 1.1rem;
  font-weight: bold;
  margin: 0.5rem 0;
}

.card-desc {
  font-size: 0.85rem;
  color: #bdbdbd;
}

.card-green .card-value {
  color: #4caf50;
}

.card-orange .card-value {
  color: #ff9800;
}

.card-blue .card-value {
  color: #2196f3;
}

.group {
  background: #3c3f41;
  border: 2px solid #555;
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 1rem;
}

.group h2 {
  font-size: 0.95rem;
  margin: -0.5rem 0 0.75rem 0;
}

.variance-row {
  display: flex;
  gap: 1rem;
  align-items: flex-start;
  flex-wrap: wrap;
}

.variance-labels p {
  margin: 0.25rem 0;
}

.color-green {
  color: #4caf50;
}

.color-orange {
  color: #ff9800;
}

.color-blue {
  color: #2196f3;
}

.var-bar {
  flex: 1;
  min-width: 180px;
  height: 28px;
  display: flex;
  border-radius: 4px;
  overflow: hidden;
  background: #2b2b2b;
  border: 1px solid #555;
}

.var-seg.genetic {
  background: #4caf50;
}

.var-seg.env {
  background: #ff9800;
}

.var-seg.residual {
  background: #2196f3;
}

.placeholder {
  flex: 1;
  min-height: 120px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #2b2b2b;
  border: 2px dashed #555;
  border-radius: 8px;
  color: #888;
}

.hist-bars {
  display: flex;
  align-items: flex-end;
  gap: 3px;
  min-height: 120px;
  padding: 0.5rem;
  background: #2b2b2b;
  border-radius: 8px;
  border: 1px solid #555;
}

.hist-col {
  flex: 1;
  display: flex;
  align-items: flex-end;
  justify-content: center;
}

.hist-bar {
  width: 100%;
  background: linear-gradient(180deg, #6f8fc8 0%, #5577b2 100%);
  border-radius: 2px 2px 0 0;
  min-height: 2px;
}

.breeding-row {
  display: flex;
  gap: 1rem;
  margin-bottom: 1rem;
  flex-wrap: wrap;
}

.group.half {
  flex: 1;
  min-width: 240px;
}

.table-control {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.75rem;
  flex-wrap: wrap;
}

.data-table {
  width: 100%;
  border-collapse: collapse;
}

.data-table th,
.data-table td {
  padding: 8px 12px;
  border: 1px solid #555;
  text-align: left;
}

.data-table th {
  background: #4a5b7c;
  color: #fff;
}
</style>
