<script setup>
import { onBeforeUnmount, onMounted, reactive, ref, computed, watch, nextTick } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { api } from './api'
import ItineraryMap from './views/ItineraryMap.vue'
import DestinationCards from './views/DestinationCards.vue'
import AttractionPicker from './views/AttractionPicker.vue'
import { cityArt, cityMeta, popularCities } from './art/cityArt'
import { attractionArt } from './art/attractionArt'

const form = reactive({
  destination: '',
  origin: '上海',
  start_date: '',
  days: 3,
  budget: 3000,
  travelers: 1,
  transport: '高铁',
  preferences: [],
  dining: '当地特色',
  accommodation: '舒适型',
  pace: '适中',
  avoid: '',
  extra: ''
})

const TRANSPORTS = ['高铁', '飞机', '自驾', '不限']
const PREFERENCES = ['人文', '自然', '网红', '轻松', '徒步', '美食', '亲子']
const PACES = ['轻松', '适中', '密集']
const DININGS = ['当地特色', '经济', '精致']
const ACCOMMODATIONS = ['经济型', '舒适型', '高档型', '豪华型']
const BUDGET_PRESETS = [1500, 3000, 5000, 8000]

const cities = ref([])
const health = ref({})
const history = ref([])
const result = ref(null)
const loading = ref(false)
const stage = ref('')
const activeTab = ref('itinerary')
const drawerVisible = ref(false)
const modifyAction = ref('重新规划')
const modifyTarget = ref('')
const modifyValue = ref('')
// ===== 对话式修改 =====
const chatInput = ref('')
const chatMessages = ref([])
const chatSending = ref(false)
const modifyMode = ref('chat') // chat=对话, form=表单（降级备用）
const appConfig = ref({ amap_enabled: false })
const resultPanel = ref(null)

// ===== 规划模式：智能推荐 / 自选景点 =====
const MAX_PER_DAY = 3
const planMode = ref('auto')
const cityAttractions = ref([])
const attractionsLoading = ref(false)
const selectedAttractions = ref([])
const maxSelectable = computed(() => Math.max(1, Number(form.days) || 1) * MAX_PER_DAY)

function togglePreference(p) {
  const i = form.preferences.indexOf(p)
  if (i >= 0) form.preferences.splice(i, 1)
  else form.preferences.push(p)
}

async function loadAttractions(city) {
  selectedAttractions.value = []
  cityAttractions.value = []
  attractionsLoading.value = false
  if (!city) return
  attractionsLoading.value = true
  try {
    const res = await api.cityAttractions(city)
    if (form.destination === city) cityAttractions.value = res.attractions || []
  } catch (e) {
    if (form.destination === city) ElMessage.error(`景点加载失败：${e.message}`)
  } finally {
    if (form.destination === city) attractionsLoading.value = false
  }
}

watch(() => form.destination, (city) => {
  if (planMode.value === 'pick') loadAttractions(city)
})
watch(planMode, (mode) => {
  if (mode !== 'pick') return
  if (form.destination) loadAttractions(form.destination)
  else ElMessage.info('先选择目的地城市，再挑选想去的景点')
})
watch(maxSelectable, (limit) => {
  if (selectedAttractions.value.length <= limit) return
  selectedAttractions.value = selectedAttractions.value.slice(0, limit)
  ElMessage.warning(`每天最多选 ${MAX_PER_DAY} 个景点，已保留前 ${limit} 个`)
})

// ===== 评测中台 =====
const evalVisible = ref(false)
const evalCases = ref([])
const evalCategories = ref([])
const evalConfig = ref({})
const evalReport = ref(null)
const evalMode = ref('rule')
const selectedCases = ref([])
const evalRunning = ref(false)
const evalStage = ref('')

async function loadEvalMeta() {
  try {
    const [c, cfg, r] = await Promise.all([api.evalCases(), api.evalConfig(), api.evalReport()])
    evalCases.value = c.cases || []
    evalCategories.value = c.categories || []
    evalConfig.value = cfg || {}
    if (r.exists) evalReport.value = r.report
  } catch (e) {
    ElMessage.error(`评测数据加载失败：${e.message}`)
  }
}

function openEval() {
  evalVisible.value = true
  loadEvalMeta()
}

async function runEval() {
  evalRunning.value = true
  evalStage.value = '正在批量执行评测用例…'
  try {
    const report = await api.evalRun({ mode: evalMode.value, case_ids: selectedCases.value.length ? selectedCases.value : null })
    evalReport.value = report
    ElMessage.success(`评测完成：${report.success_count}/${report.case_count} 用例通过，总分 ${report.overall_score}`)
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    evalRunning.value = false
    evalStage.value = ''
  }
}

const scoreColor = (s) => (s >= 90 ? '#3f7355' : s >= 75 ? '#b8862f' : '#b13a20')
const scoreTag = (s) => (s >= 90 ? 'success' : s >= 75 ? 'warning' : 'danger')
const dimEntries = (obj) => Object.entries(obj || {}).map(([k, v]) => ({ name: k, value: v }))

// 数据来源 / 检索依据 → 文案
const sourceLabel = (s) => ({ tuniu: '途牛实时', estimate: '估算', mixed: '混合', none: '同城', rerank: '精排', hybrid: '多路融合', kg: '知识图谱', vector: '向量', keyword: '关键词' }[s] || '估算')
const budgetPercent = computed(() => {
  if (!result.value?.plan?.budget?.budget) return 0
  const b = result.value.plan.budget
  return Math.min(Math.round((b.total / b.budget) * 100), 100)
})

const SLOT_FIELDS = { 上午: 'morning', 下午: 'afternoon', 晚上: 'evening' }
const SLOT_TIMES = { 上午: '08:30', 下午: '13:30', 晚上: '18:30' }
const SLOTS = ['上午', '下午', '晚上']

const STAGES = ['需求解析', '知识检索', '事实预取', '一次成稿', '核算预算', '校验行程']

// 预算合计数字滚动
const displayTotal = ref(0)
let totalRaf = 0
function animateTotal(target) {
  cancelAnimationFrame(totalRaf)
  const from = displayTotal.value
  const to = Number(target) || 0
  const start = performance.now()
  const duration = 800
  const tick = (now) => {
    const p = Math.min((now - start) / duration, 1)
    const eased = 1 - Math.pow(1 - p, 4)
    displayTotal.value = Math.round(from + (to - from) * eased)
    if (p < 1) totalRaf = requestAnimationFrame(tick)
  }
  totalRaf = requestAnimationFrame(tick)
}
watch(() => result.value?.plan?.budget?.total, (val) => {
  if (val !== undefined) animateTotal(val)
})
onBeforeUnmount(() => cancelAnimationFrame(totalRaf))

function formatWhen(value) {
  if (!value) return ''
  const d = new Date(value)
  if (Number.isNaN(d.getTime())) return value
  const pad = (n) => String(n).padStart(2, '0')
  return `${d.getMonth() + 1}月${d.getDate()}日 ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function runStageAnimation() {
  let i = 0
  let sec = 0
  stage.value = STAGES[0]
  const timer = setInterval(() => {
    sec += 0.5
    i = (i + 1) % STAGES.length  // 循环播放，避免长时间停在最后一步像卡死
    stage.value = `${STAGES[i]} · ${sec.toFixed(0)}s`
  }, 500)
  return timer
}

function slotActivity(day, slot) {
  return day[SLOT_FIELDS[slot]] || null
}

function scrollToResult() {
  nextTick(() => {
    if (window.innerWidth < 980) resultPanel.value?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  })
}

async function refreshHistory() {
  history.value = await api.history()
}

async function loadMeta() {
  try {
    const [h, c, hist, cfg] = await Promise.all([
      api.health(),
      api.cities(),
      api.history(),
      api.config().catch(() => ({ amap_enabled: false }))
    ])
    health.value = h
    cities.value = c.cities || []
    history.value = hist
    appConfig.value = cfg
  } catch (e) {
    ElMessage.warning(`后端连接失败：${e.message}`)
  }
}

onMounted(loadMeta)

async function submit() {
  if (!form.days || !form.budget) {
    ElMessage.warning('请填写天数与预算')
    return
  }
  const picking = planMode.value === 'pick'
  if (picking) {
    if (!form.destination) {
      ElMessage.warning('自选景点模式请先选择目的地城市')
      return
    }
    if (!selectedAttractions.value.length) {
      ElMessage.warning('请至少选择一个想去的景点')
      return
    }
    if (selectedAttractions.value.length > maxSelectable.value) {
      ElMessage.warning(`每天最多选 ${MAX_PER_DAY} 个景点，${form.days} 天最多 ${maxSelectable.value} 个`)
      return
    }
  }
  const timer = runStageAnimation()
  loading.value = true
  try {
    const payload = {
      ...form,
      selected_attractions: picking ? [...selectedAttractions.value] : [],
      avoid: form.avoid ? form.avoid.split(/[,，、\s]+/).filter(Boolean) : []
    }
    result.value = await api.plan(payload)
    activeTab.value = 'itinerary'
    chatMessages.value = []  // 新方案清空对话
    await refreshHistory()
    scrollToResult()
    ElMessage.success('行程手记已生成')
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    clearInterval(timer)
    stage.value = ''
    loading.value = false
  }
}

async function applyModify() {
  if (!result.value?.plan?.id) return
  loading.value = true
  try {
    result.value = await api.modify({
      plan_id: result.value.plan.id,
      action: modifyAction.value,
      target: modifyTarget.value,
      value: modifyValue.value
    })
    await refreshHistory()
    ElMessage.success('行程已更新')
    modifyTarget.value = ''
    modifyValue.value = ''
  } catch (e) {
    ElMessage.error(e.message)
  } finally {
    loading.value = false
  }
}

async function sendChat() {
  const msg = chatInput.value.trim()
  if (!msg || !result.value?.plan?.id || chatSending.value) return
  chatSending.value = true
  chatInput.value = ''
  // 乐观更新：先显示用户消息
  chatMessages.value = [...chatMessages.value, { role: 'user', content: msg }]
  try {
    const resp = await api.chatModify({ plan_id: result.value.plan.id, message: msg })
    result.value = { ...result.value, plan: resp.plan, engine: resp.engine }
    chatMessages.value = resp.messages || chatMessages.value
    await refreshHistory()
  } catch (e) {
    chatMessages.value = [
      ...chatMessages.value.slice(0, -1),
      { role: 'user', content: msg },
      { role: 'assistant', content: `调整失败：${e.message}` }
    ]
    ElMessage.error(e.message)
  } finally {
    chatSending.value = false
  }
}

async function loadPlan(id) {
  try {
    result.value = await api.getHistory(id)
    try {
      const chat = await api.chatHistory(id)
      chatMessages.value = chat.messages || []
    } catch (e) { chatMessages.value = [] }
    drawerVisible.value = false
    scrollToResult()
    ElMessage.success('已载入历史行程')
  } catch (e) {
    ElMessage.error(e.message)
  }
}

async function removePlan(id) {
  try {
    await ElMessageBox.confirm('确定删掉这条行程手记吗？', '提示', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '再想想' })
    await api.deleteHistory(id)
    await refreshHistory()
    ElMessage.success('已删除')
  } catch (e) {
    if (e !== 'cancel') ElMessage.error(e.message)
  }
}

function exportMarkdown() {
  const p = result.value?.plan
  if (!p) return
  const lines = [`# ${p.title}`, '', p.summary, '', '## 每日行程', '']
  p.daily_plans.forEach((d) => {
    lines.push(`### 第${d.day}天 ${d.date} · ${d.theme}`)
    SLOTS.forEach((label) => {
      const act = slotActivity(d, label)
      if (act) lines.push(`- **${label}** ${act.title}（${act.duration}小时，${act.cost}元）${act.note}`)
    })
    lines.push(`- 餐饮：${d.meals.join(' / ')}`, `- 住宿区域：${d.hotel_area}`, `- 交通：${d.transport_note}`, '')
  })
  lines.push('## 预算明细', '')
  p.budget.items.forEach((i) => lines.push(`- ${i.category}：${i.amount} 元（${i.note}）`))
  lines.push(`- **合计：${p.budget.total} 元 / 预算 ${p.budget.budget} 元**`, '', '## 出行提示', '')
  p.tips.forEach((t) => lines.push(`- ${t}`))
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = `${p.title}.md`
  a.click()
  URL.revokeObjectURL(a.href)
}
</script>

<template>
  <div class="page">
    <!-- ===== 页头 ===== -->
    <header class="site-head">
      <div class="site-head-inner">
        <div class="brand">
          <span class="seal" aria-hidden="true">随</span>
          <div class="brand-copy">
            <div class="brand-line">
              <h1>随行</h1>
              <span class="brand-en">SUI XING · TRAVEL NOTES</span>
            </div>
            <p>不赶景点，把一趟旅行写成手记</p>
          </div>
        </div>
        <nav class="head-actions" aria-label="页面操作">
          <span class="status"><i class="status-dot" :class="{ off: !health.llm }"></i>{{ health.llm ? '智能体在线' : '规则模式' }}</span>
          <button type="button" class="text-btn" @click="drawerVisible = true">历史<sup>{{ history.length }}</sup></button>
          <button type="button" class="text-btn" @click="openEval">评测台</button>
        </nav>
      </div>
    </header>

    <!-- 滚动目的地提示带 -->
    <div class="ticker" aria-hidden="true">
      <div class="ticker-track">
        <div v-for="n in 2" :key="n" class="ticker-group">
          <span v-for="c in popularCities" :key="`${n}-${c}`" class="ticker-item">
            <b>{{ c }}</b><em>{{ cityMeta(c).tag }}</em>
          </span>
        </div>
      </div>
    </div>

    <main class="workspace">
      <!-- ===== 左：行前手记 ===== -->
      <aside class="notes-panel">
        <span class="tape" aria-hidden="true"></span>
        <div class="panel-kicker"><span>PLANNING NOTES</span><span>ISSUE 01</span></div>
        <h2 class="panel-title">行前手记</h2>
        <p class="panel-lead">选一座城，写下偏好，剩下的交给随行。</p>

        <div class="mode-switch" role="tablist" aria-label="规划模式">
          <span class="mode-thumb" :style="{ transform: planMode === 'auto' ? 'translateX(0)' : 'translateX(100%)' }"></span>
          <button type="button" role="tab" class="mode-btn" :class="{ active: planMode === 'auto' }" :aria-selected="planMode === 'auto'" @click="planMode = 'auto'">
            <i class="mode-dot"></i>智能推荐
          </button>
          <button type="button" role="tab" class="mode-btn" :class="{ active: planMode === 'pick' }" :aria-selected="planMode === 'pick'" @click="planMode = 'pick'">
            <i class="mode-dot"></i>自选景点
          </button>
        </div>

        <DestinationCards v-model="form.destination" :cities="cities" />
        <AttractionPicker
          v-if="planMode === 'pick'"
          v-model="selectedAttractions"
          :city="form.destination"
          :attractions="cityAttractions"
          :loading="attractionsLoading"
          :days="form.days"
          :max="maxSelectable"
        />

        <div class="section-tag"><span>基本信息</span><i>BASICS</i></div>
        <div class="field-grid two">
          <div class="field">
            <label class="field-label" for="origin">出发地</label>
            <el-input id="origin" v-model="form.origin" placeholder="上海" />
          </div>
          <div class="field">
            <label class="field-label" for="start-date">出发日期</label>
            <el-date-picker id="start-date" v-model="form.start_date" type="date" value-format="YYYY-MM-DD" placeholder="可选" style="width:100%" />
          </div>
          <div class="field">
            <span class="field-label">出行天数</span>
            <el-input-number v-model="form.days" :min="1" :max="15" controls-position="right" />
          </div>
          <div class="field">
            <span class="field-label">出行人数</span>
            <el-input-number v-model="form.travelers" :min="1" :max="20" controls-position="right" />
          </div>
        </div>

        <div class="field">
          <span class="field-label">总预算（元）</span>
          <el-input-number v-model="form.budget" :min="100" :step="500" controls-position="right" style="width:100%" />
          <div class="chip-row presets">
            <button v-for="b in BUDGET_PRESETS" :key="b" type="button" class="chip preset" :class="{ on: form.budget === b }" @click="form.budget = b">¥{{ b }}</button>
          </div>
        </div>

        <div class="section-tag"><span>偏好与节奏</span><i>PREFERENCES</i></div>

        <div class="field">
          <span class="field-label">出行方式</span>
          <div class="chip-row">
            <button v-for="t in TRANSPORTS" :key="t" type="button" class="chip" :class="{ on: form.transport === t }" :aria-pressed="form.transport === t" @click="form.transport = t">{{ t }}</button>
          </div>
        </div>

        <div class="field">
          <span class="field-label">旅行偏好（可多选）</span>
          <div class="chip-row">
            <button v-for="p in PREFERENCES" :key="p" type="button" class="chip" :class="{ on: form.preferences.includes(p) }" :aria-pressed="form.preferences.includes(p)" @click="togglePreference(p)">{{ p }}</button>
          </div>
        </div>

        <div class="field-grid two">
          <div class="field">
            <span class="field-label">行程节奏</span>
            <div class="chip-row">
              <button v-for="p in PACES" :key="p" type="button" class="chip" :class="{ on: form.pace === p }" :aria-pressed="form.pace === p" @click="form.pace = p">{{ p }}</button>
            </div>
          </div>
          <div class="field">
            <span class="field-label">饮食偏好</span>
            <div class="chip-row">
              <button v-for="d in DININGS" :key="d" type="button" class="chip" :class="{ on: form.dining === d }" :aria-pressed="form.dining === d" @click="form.dining = d">{{ d }}</button>
            </div>
          </div>
        </div>

        <div class="field">
          <span class="field-label">住宿偏好</span>
          <div class="chip-row">
            <button v-for="a in ACCOMMODATIONS" :key="a" type="button" class="chip" :class="{ on: form.accommodation === a }" :aria-pressed="form.accommodation === a" @click="form.accommodation = a">{{ a }}</button>
          </div>
        </div>

        <div class="field">
          <label class="field-label" for="avoid">想避开的（逗号分隔）</label>
          <el-input id="avoid" v-model="form.avoid" placeholder="如：博物馆、网红街" />
        </div>

        <div class="field">
          <label class="field-label" for="extra">补充一句</label>
          <el-input id="extra" v-model="form.extra" type="textarea" :rows="2" resize="none" placeholder="如：带老人同行，少走路；想多留点时间拍照" />
        </div>

        <button type="button" class="plan-btn" :disabled="loading" @click="submit">
          <span v-if="loading" class="plan-btn-loading"><i class="btn-spinner"></i>{{ stage || '正在规划…' }}</span>
          <template v-else>
            <span>{{ planMode === 'pick' ? '生成自选景点行程' : '开始规划行程' }}</span>
            <i class="plan-arrow" aria-hidden="true">→</i>
          </template>
        </button>
        <p class="plan-footnote">约 8 秒生成 · 生成后可对话微调</p>
      </aside>

      <!-- ===== 右：行程手记 ===== -->
      <section ref="resultPanel" class="journal-panel" aria-live="polite">
        <div v-if="loading" class="loading-veil">
          <svg class="loader-route" viewBox="0 0 320 74" fill="none" aria-hidden="true">
            <path d="M10 54 C 70 54, 82 16, 146 16 S 226 60, 310 24" stroke="var(--vermilion)" stroke-width="1.6" stroke-dasharray="6 8" stroke-linecap="round" />
            <circle cx="10" cy="54" r="4" fill="var(--ink)" />
            <circle cx="310" cy="24" r="5" fill="var(--vermilion)" />
            <g class="loader-compass">
              <circle cx="160" cy="16" r="12" fill="var(--paper-2)" stroke="var(--ink)" stroke-width="1.2" />
              <path d="M160 8 L163.5 16 L160 24 L156.5 16 Z" fill="var(--vermilion)" />
            </g>
          </svg>
          <div class="loading-stage">{{ stage || '正在规划…' }}</div>
          <div class="loading-sub">正在翻攻略、排路线、算预算</div>
        </div>

        <header class="journal-head">
          <div>
            <span class="eyebrow">ITINERARY</span>
            <h2>行程手记</h2>
          </div>
          <div v-if="result" class="journal-tools">
            <button type="button" class="ghost-btn" @click="exportMarkdown">导出 Markdown</button>
            <span class="engine-stamp">{{ result.engine === 'llm' ? '大模型执笔' : '规则引擎' }}</span>
          </div>
        </header>

        <!-- 空状态 -->
        <div v-if="!result" class="welcome">
          <div class="welcome-art-wrap">
            <div class="welcome-art" v-html="cityArt('桂林')"></div>
            <span class="welcome-stamp">即刻<br>出发</span>
          </div>
          <div class="welcome-copy">
            <span class="eyebrow">WHERE TO NEXT</span>
            <h3>下一站，<br><em>去哪儿？</em></h3>
            <p>在左边挑一座心动的城，写上天数、预算和偏好。查攻略、排路线、算花费这些琐事，交给随行就好。</p>
            <ol class="how">
              <li><b>01</b><span>选目的地，或自己勾选想去的景点</span></li>
              <li><b>02</b><span>写清天数、预算与旅行偏好</span></li>
              <li><b>03</b><span>收下一份能照着走的行程手记</span></li>
            </ol>
          </div>
        </div>

        <template v-else>
          <!-- 封面 -->
          <div class="plan-cover" :key="result.plan.id">
            <div class="plan-cover-art" v-html="cityArt(result.plan.destination)"></div>
            <div class="cover-scrim"></div>
            <div class="cover-copy">
              <span class="cover-kicker">DESTINATION · {{ result.plan.destination }}</span>
              <h3>{{ result.plan.destination }}</h3>
              <p>{{ cityMeta(result.plan.destination).tag }}</p>
            </div>
            <div class="cover-mark" aria-hidden="true">随行手记</div>
          </div>

          <!-- 概览 -->
          <div class="summary">
            <div class="summary-copy">
              <span class="eyebrow">TRIP NOTE · {{ result.plan.days }} DAYS</span>
              <h2>{{ result.plan.title }}</h2>
              <p>{{ result.plan.summary }}</p>
              <div class="meta-line">
                <span>{{ result.plan.destination }}</span>
                <span v-if="result.plan.request?.selected_attractions?.length" class="is-red">自选 {{ result.plan.request.selected_attractions.length }} 个景点</span>
                <span>{{ result.plan.days }} 天</span>
                <span>{{ result.plan.request.travelers }} 人</span>
                <span :class="result.plan.budget.within_budget ? '' : 'is-over'">{{ result.plan.budget.within_budget ? '预算内' : '超出预算' }}</span>
              </div>
            </div>
            <div class="budget-dial">
              <svg class="dial-ring" viewBox="0 0 100 100" aria-hidden="true">
                <circle class="dial-track" cx="50" cy="50" r="42" />
                <circle class="dial-fill" cx="50" cy="50" r="42" pathLength="100" :style="{ '--ring-p': budgetPercent }" />
              </svg>
              <div class="dial-center">
                <b>{{ budgetPercent }}%</b>
                <small>预算使用</small>
              </div>
              <div class="dial-total">合计 <b>¥{{ displayTotal }}</b> <em>/ {{ result.plan.budget.budget }}</em></div>
            </div>
          </div>

          <el-tabs v-model="activeTab" class="journal-tabs">
            <el-tab-pane name="itinerary">
              <template #label><span class="tab-label"><i>01</i>行程</span></template>
              <div class="day-list">
                <article v-for="(d, di) in result.plan.daily_plans" :key="d.day" class="day-sheet" :style="{ '--i': Math.min(di, 6) }">
                  <header class="day-head">
                    <div class="day-badge"><small>DAY</small><b>{{ String(d.day).padStart(2, '0') }}</b></div>
                    <div class="day-title">
                      <h3>{{ d.theme }}</h3>
                      <p>{{ d.date }} · 预估花费 ¥{{ d.estimated_cost }}</p>
                    </div>
                    <div class="load-meter">
                      <span>行程负荷 {{ (d.load_score * 100).toFixed(0) }}%</span>
                      <div class="meter"><i :style="{ width: Math.min(d.load_score * 100, 100) + '%' }"></i></div>
                    </div>
                  </header>

                  <div class="schedule">
                    <div v-for="(slot, si) in SLOTS" :key="slot" class="slot-row" :class="{ empty: !slotActivity(d, slot) }" :style="{ '--si': si }">
                      <div class="slot-time"><b>{{ SLOT_TIMES[slot] }}</b><span>{{ slot }}</span></div>
                      <template v-if="slotActivity(d, slot)">
                        <div class="slot-art" v-html="attractionArt(slotActivity(d, slot))"></div>
                        <div class="slot-main">
                          <div class="slot-top">
                            <b>{{ slotActivity(d, slot).title }}</b>
                            <span class="slot-cost">¥{{ slotActivity(d, slot).cost || 0 }} · {{ slotActivity(d, slot).duration }}h</span>
                          </div>
                          <p class="slot-note">{{ slotActivity(d, slot).note }}</p>
                          <div class="slot-meta">
                            <span>{{ slotActivity(d, slot).location }}</span>
                            <span v-if="slotActivity(d, slot).category">{{ slotActivity(d, slot).category }}</span>
                          </div>
                        </div>
                      </template>
                      <template v-else>
                        <div class="slot-empty"><span>空档</span>自由安排，慢慢逛</div>
                      </template>
                    </div>
                  </div>

                  <footer class="day-foot">
                    <span><i>食</i>{{ d.meals.join(' / ') }}</span>
                    <span><i>宿</i>{{ d.hotel_area }}</span>
                    <span><i>行</i>{{ d.transport_note }}</span>
                  </footer>
                </article>
              </div>
            </el-tab-pane>

            <el-tab-pane name="agent">
              <template #label><span class="tab-label"><i>02</i>思考过程</span></template>
              <div class="engine-line">
                <span class="pill dark">{{ result.engine === 'llm' ? 'ReAct 智能体引擎' : '规则引擎' }}</span>
                <span v-if="result.fell_back" class="pill danger">已从大模型自动降级</span>
                <span v-if="result.plan.truncated" class="pill warn">迭代达到上限</span>
              </div>
              <p class="engine-desc">
                {{ result.engine === 'llm'
                  ? '这份行程由大模型通过 Function Calling 自主调用工具生成，下面保留完整的思考与工具调用链。'
                  : '规则引擎按「思考 → 行动 → 观察 → 修正」的迭代轨迹排出行程，下面保留完整过程。' }}
              </p>

              <template v-if="result.plan.reasoning">
                <div class="reasoning-note"><b>编排理由：</b>{{ result.plan.reasoning }}</div>
              </template>

              <template v-if="result.plan.tool_calls && result.plan.tool_calls.length">
                <div class="sub-head"><b>工具调用</b>共 {{ result.plan.tool_calls.length }} 次，点开看明细</div>
                <details v-for="(tc, i) in result.plan.tool_calls" :key="i" class="tool-entry">
                  <summary>
                    <span class="tool-status" :class="{ fail: !tc.ok }">{{ tc.ok ? '成功' : '失败' }}</span>
                    <span class="tool-name">{{ tc.tool }}</span>
                    <code class="tool-args">{{ JSON.stringify(tc.arguments).slice(0, 90) }}</code>
                  </summary>
                  <pre class="tool-result">{{ tc.result }}</pre>
                </details>
              </template>

              <template v-if="result.iterations && result.iterations.length">
                <div class="sub-head"><b>迭代轨迹</b>思考 → 行动 → 观察 → 修正</div>
                <div class="steps">
                  <div v-for="(s, i) in result.iterations" :key="s.round + s.phase + i" class="step-item">
                    <div class="step-round">ROUND {{ s.round }}</div>
                    <div class="step-body">
                      <span class="step-phase" :data-phase="s.phase">{{ s.phase }}</span>
                      <p><b>思考：</b>{{ s.thought }}</p>
                      <p><b>行动：</b>{{ s.action }}</p>
                      <p><b>观察：</b>{{ s.observation }}</p>
                      <p><b>决策：</b>{{ s.decision }}</p>
                    </div>
                  </div>
                </div>
              </template>
            </el-tab-pane>

            <el-tab-pane name="map">
              <template #label><span class="tab-label"><i>03</i>地图时间轴</span></template>
              <ItineraryMap :plan="result.plan" :amap-key="appConfig.amap_js_key || ''" />
            </el-tab-pane>

            <el-tab-pane name="budget">
              <template #label><span class="tab-label"><i>04</i>预算</span></template>
              <div class="budget-sheet">
                <div class="budget-row head"><span>项目</span><span>来源</span><span>金额</span></div>
                <div v-for="(item, i) in result.plan.budget.items" :key="i" class="budget-row" :style="{ '--i': Math.min(i, 8) }">
                  <div class="budget-cat">
                    <b>{{ item.category }}</b>
                    <p>{{ item.note }}</p>
                  </div>
                  <span class="source-pill" :data-src="item.data_source">{{ sourceLabel(item.data_source) }}</span>
                  <span class="budget-amt">¥{{ item.amount }}</span>
                </div>
                <div class="budget-foot">
                  <div>
                    <span>合计</span>
                    <b>¥{{ result.plan.budget.total }}</b>
                    <em>/ 预算 ¥{{ result.plan.budget.budget }}</em>
                  </div>
                  <span class="verdict" :class="{ over: !result.plan.budget.within_budget }">{{ result.plan.budget.suggestion }}</span>
                </div>
              </div>
            </el-tab-pane>

            <el-tab-pane name="tips">
              <template #label><span class="tab-label"><i>05</i>出行贴士</span></template>
              <ol v-if="result.plan.tips.length" class="tips-list">
                <li v-for="(tip, i) in result.plan.tips" :key="i" :style="{ '--i': Math.min(i, 8) }">
                  <span>{{ String(i + 1).padStart(2, '0') }}</span>
                  <p>{{ tip }}</p>
                </li>
              </ol>
              <p v-else class="muted">暂无额外提示</p>
            </el-tab-pane>

            <el-tab-pane name="rag">
              <template #label><span class="tab-label"><i>06</i>知识来源</span></template>
              <div v-if="result.plan.rag_sources?.length" class="rag-tags">
                <span v-for="s in result.plan.rag_sources" :key="s" class="rag-tag">{{ s }}</span>
              </div>
              <p class="rag-note">共检索 {{ result.rag_hits.length }} 个知识片段，用于景点筛选与贴士生成。</p>
              <div class="hit-list">
                <div v-for="(row, i) in result.rag_hits" :key="i" class="hit-card" :style="{ '--i': Math.min(i, 8) }">
                  <div class="hit-head">
                    <b>{{ row.source }}</b>
                    <span>{{ row.category }}</span>
                    <span class="rag-tag">{{ sourceLabel(row.score_source) }}</span>
                    <span class="hit-score">
                      <span class="hit-bar"><i :style="{ width: Math.round(row.score * 100) + '%' }"></i></span>
                      {{ Math.round(row.score * 100) }}%
                    </span>
                  </div>
                  <p>{{ row.content }}</p>
                </div>
              </div>
            </el-tab-pane>
          </el-tabs>

          <!-- 二次修改 -->
          <section class="revision">
            <div class="revision-head">
              <div>
                <span class="eyebrow">REVISE</span>
                <h3>再改改</h3>
              </div>
              <div class="seg-mini" role="tablist" aria-label="修改方式">
                <button type="button" :class="{ on: modifyMode === 'chat' }" @click="modifyMode = 'chat'">对话</button>
                <button type="button" :class="{ on: modifyMode === 'form' }" @click="modifyMode = 'form'">表单</button>
              </div>
            </div>

            <template v-if="modifyMode === 'chat'">
              <div class="chat-window">
                <div v-if="!chatMessages.length" class="chat-empty">
                  <span class="chat-prompt">“第二天太赶了，换个轻松点的”</span>
                  <span class="chat-prompt">“把故宫加进行程”</span>
                  <span class="chat-prompt">“把预算调到 5000”</span>
                </div>
                <div v-for="(m, i) in chatMessages" :key="i" class="chat-msg" :class="m.role === 'user' ? 'user' : 'assistant'">
                  <b>{{ m.role === 'user' ? '我' : '随行' }}</b>
                  <p>{{ m.content }}</p>
                </div>
                <div v-if="chatSending" class="chat-typing" aria-label="正在回复"><span></span><span></span><span></span></div>
              </div>
              <div class="chat-compose">
                <el-input v-model="chatInput" placeholder="用一句话告诉我怎么改…" @keyup.enter="sendChat" :disabled="chatSending" />
                <button type="button" class="ink-btn small" :disabled="chatSending" @click="sendChat">发送</button>
              </div>
            </template>

            <div v-else class="modify-bar">
              <el-select v-model="modifyAction" style="width:130px">
                <el-option v-for="a in ['重新规划','增加景点','删除景点','切换节奏','调整预算','补充要求']" :key="a" :label="a" :value="a" />
              </el-select>
              <el-input v-model="modifyTarget" style="width:180px" placeholder="景点名 / 要求" />
              <el-input v-model="modifyValue" style="width:130px" placeholder="值（如 0.8）" />
              <button type="button" class="ink-btn small" :disabled="loading" @click="applyModify">应用修改</button>
            </div>
          </section>
        </template>
      </section>
    </main>

    <!-- ===== 历史抽屉 ===== -->
    <el-drawer v-model="drawerVisible" title="历史手记" size="440px">
      <div v-if="!history.length" class="drawer-empty">还没有写下的行程，去规划第一趟吧。</div>
      <article v-for="(h, i) in history" :key="h.id" class="history-item" :style="{ '--i': Math.min(i, 8) }">
        <div class="history-body">
          <span class="history-no">{{ String(i + 1).padStart(2, '0') }} / {{ h.destination }}</span>
          <b>{{ h.title }}</b>
          <p>{{ h.days }} 天 · 预算 ¥{{ h.budget }} · {{ formatWhen(h.created_at) }}</p>
        </div>
        <div class="history-actions">
          <button type="button" class="mini-btn solid" @click="loadPlan(h.id)">载入</button>
          <button type="button" class="mini-btn" @click="removePlan(h.id)">删除</button>
        </div>
      </article>
    </el-drawer>

    <!-- ===== 评测中台 ===== -->
    <el-dialog v-model="evalVisible" title="评测台 · 系统质量客观评估" width="900px" top="4vh">
      <p class="eval-lead">基于内置测试集批量运行规划引擎，从结果质量、偏好契合、Agent 过程、RAG 与工具、性能五个维度自动打分（纯规则计算，不消耗 Token）。</p>

      <div class="eval-control">
        <div class="eval-control-row">
          <span class="eval-label">运行模式</span>
          <el-radio-group v-model="evalMode" size="small">
            <el-radio-button value="rule">规则引擎（快·免费）</el-radio-button>
            <el-radio-button value="llm" :disabled="!evalConfig.can_run_llm">大模型（真实·耗时）</el-radio-button>
          </el-radio-group>
          <span class="eval-hint">{{ evalMode === 'rule' ? '秒级完成，评估系统结构与逻辑' : `使用 ${evalConfig.llm_model || '大模型'} 逐个规划，约数十秒` }}</span>
        </div>
        <div class="eval-control-row">
          <span class="eval-label">测试用例</span>
          <el-select v-model="selectedCases" multiple collapse-tags collapse-tags-tooltip size="small"
            placeholder="留空 = 全部用例" style="width:340px">
            <el-option v-for="c in evalCases" :key="c.id" :label="`${c.id} ${c.name}`" :value="c.id" />
          </el-select>
          <el-button type="primary" size="small" :loading="evalRunning" @click="runEval">
            {{ evalRunning ? evalStage : '开始评测' }}
          </el-button>
          <span class="eval-hint">共 {{ evalCases.length }} 个用例 · {{ evalCategories.join(' / ') }}</span>
        </div>
      </div>

      <template v-if="evalReport">
        <div class="eval-summary">
          <div class="eval-score-box">
            <div class="eval-score" :style="{ color: scoreColor(evalReport.overall_score) }">{{ evalReport.overall_score }}</div>
            <div class="eval-score-label">综合得分</div>
            <div class="eval-score-sub">{{ evalReport.success_count }}/{{ evalReport.case_count }} 用例通过</div>
          </div>
          <div class="eval-dims">
            <div v-for="d in dimEntries(evalReport.dimensions)" :key="d.name" class="eval-dim">
              <div class="eval-dim-head">
                <span>{{ d.name }}</span>
                <b :style="{ color: scoreColor(d.value) }">{{ d.value }}</b>
              </div>
              <el-progress :percentage="d.value" :stroke-width="6" :show-text="false" :color="scoreColor(d.value)" />
            </div>
          </div>
        </div>

        <div class="eval-meta-line">
          <span class="rag-tag">报告 {{ evalReport.id }}</span>
          <span class="rag-tag">模式 {{ evalReport.mode }}</span>
          <span class="rag-tag">模型 {{ evalReport.model }}</span>
          <span class="eval-hint">平均时延 {{ evalReport.avg_latency_ms }} ms · 总耗时 {{ (evalReport.total_duration_ms / 1000).toFixed(1) }} s</span>
        </div>

        <el-table :data="evalReport.results" border size="small" class="eval-table" height="300">
          <el-table-column prop="case_id" label="ID" width="55" />
          <el-table-column prop="name" label="用例" width="150" />
          <el-table-column prop="category" label="类型" width="80">
            <template #default="{ row }"><span class="rag-tag">{{ row.category }}</span></template>
          </el-table-column>
          <el-table-column prop="total_score" label="总分" width="80" sortable>
            <template #default="{ row }"><b :style="{ color: scoreColor(row.total_score) }">{{ row.total_score }}</b></template>
          </el-table-column>
          <el-table-column label="结果质量" width="90">
            <template #default="{ row }">{{ row.dimensions?.['结果质量'] ?? '-' }}</template>
          </el-table-column>
          <el-table-column label="偏好契合" width="90">
            <template #default="{ row }">{{ row.dimensions?.['偏好契合'] ?? '-' }}</template>
          </el-table-column>
          <el-table-column label="Agent过程" width="95">
            <template #default="{ row }">{{ row.dimensions?.['Agent过程'] ?? '-' }}</template>
          </el-table-column>
          <el-table-column prop="latency_ms" label="时延ms" width="85" />
          <el-table-column type="expand" width="40">
            <template #default="{ row }">
              <div class="eval-metrics">
                <div v-for="m in row.metrics" :key="m.key" class="eval-metric-row">
                  <el-tag :type="scoreTag(m.score)" size="small" effect="plain" class="eval-metric-score">{{ m.score }}</el-tag>
                  <b class="eval-metric-name">{{ m.name }}</b>
                  <span class="eval-metric-detail">{{ m.detail }}</span>
                </div>
                <div v-if="row.error" class="eval-error">错误：{{ row.error }}</div>
              </div>
            </template>
          </el-table-column>
        </el-table>
      </template>
      <div v-else class="eval-empty">尚无评测报告，点击「开始评测」运行内置测试集。</div>
    </el-dialog>
  </div>
</template>

<style>
/* ============================================================
   随行 · 页面样式（全局，覆盖 Element Plus 默认皮肤）
   ============================================================ */

.page {
  position: relative;
  min-height: 100vh;
  background:
    radial-gradient(1000px 520px at 88% -8%, rgba(201, 150, 63, 0.12), transparent 62%),
    radial-gradient(760px 420px at -6% 22%, rgba(44, 92, 80, 0.07), transparent 60%),
    linear-gradient(180deg, #f4efe3 0%, #f2ecdf 46%, #eee7d8 100%);
  color: var(--ink);
}

/* ---------- 页头 ---------- */
.site-head {
  position: sticky;
  top: 0;
  z-index: 50;
  background: rgba(244, 239, 227, 0.9);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--line);
}
.site-head-inner {
  max-width: 1380px;
  margin: 0 auto;
  padding: 13px 30px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
}
.brand { display: flex; align-items: center; gap: 13px; }
.seal {
  width: 42px; height: 42px; flex-shrink: 0;
  display: grid; place-items: center;
  background: var(--vermilion);
  color: #fff8ee;
  font-family: var(--font-display);
  font-size: 23px; font-weight: 700;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(255, 248, 238, 0.35), 0 4px 10px -4px rgba(168, 58, 33, 0.6);
  transform: rotate(-2deg);
}
.brand-line { display: flex; align-items: baseline; gap: 9px; }
.brand-copy h1 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 22px;
  font-weight: 700;
  letter-spacing: 0.16em;
  line-height: 1.1;
  color: var(--ink);
}
.brand-en {
  font-family: var(--font-latin);
  font-size: 8.5px;
  letter-spacing: 0.22em;
  color: var(--muted);
  white-space: nowrap;
}
.brand-copy p {
  margin: 3px 0 0;
  font-size: 11px;
  color: var(--muted);
  letter-spacing: 0.08em;
}
.head-actions { display: flex; align-items: center; gap: 20px; }
.status { display: flex; align-items: center; gap: 7px; font-size: 11px; color: var(--ink-3); letter-spacing: 0.06em; white-space: nowrap; }
.status-dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: var(--success);
  animation: pulse-dot 2.4s ease-out infinite;
}
.status-dot.off { background: var(--ochre); animation: none; }
.text-btn {
  position: relative;
  border: none; background: none; cursor: pointer;
  padding: 4px 0;
  font-size: 12.5px; letter-spacing: 0.1em; color: var(--ink-2);
}
.text-btn::after {
  content: '';
  position: absolute; left: 0; right: 100%; bottom: 0;
  height: 1px; background: var(--vermilion);
  transition: right 0.3s var(--ease-out);
}
.text-btn:hover::after { right: 0; }
.text-btn sup { font-family: var(--font-latin); font-size: 9px; color: var(--vermilion); margin-left: 2px; }

/* ---------- 滚动提示带 ---------- */
.ticker {
  overflow: hidden;
  background: var(--ink);
  color: #e8dfca;
  border-bottom: 1px solid var(--ink);
}
.ticker-track {
  display: flex;
  width: max-content;
  animation: marquee 42s linear infinite;
}
.ticker:hover .ticker-track { animation-play-state: paused; }
.ticker-group { display: flex; }
.ticker-item {
  display: flex; align-items: baseline; gap: 7px;
  padding: 7px 0 7px 26px;
  font-size: 10.5px; letter-spacing: 0.06em; white-space: nowrap;
}
.ticker-item b { font-family: var(--font-display); font-size: 12px; letter-spacing: 0.14em; color: #fbf8f0; }
.ticker-item em { font-style: normal; color: #b7ab92; }
.ticker-item::after { content: '◆'; font-size: 5px; color: var(--ochre); margin-left: 19px; align-self: center; }

/* ---------- 主布局 ---------- */
.workspace {
  max-width: 1380px;
  margin: 0 auto;
  padding: 28px 30px 64px;
  display: grid;
  grid-template-columns: 388px minmax(0, 1fr);
  gap: 26px;
  align-items: start;
}
.workspace > * { min-width: 0; }

/* ---------- 左：行前手记 ---------- */
.notes-panel {
  position: relative;
  background: var(--paper-2);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 22px 20px 22px;
  box-shadow: var(--shadow-sheet);
}
.tape {
  position: absolute; top: -11px; left: 50%;
  width: 116px; height: 22px;
  transform: translateX(-50%) rotate(-1.4deg);
  background: repeating-linear-gradient(135deg, rgba(201, 150, 63, 0.38) 0 7px, rgba(201, 150, 63, 0.22) 7px 14px);
  border-left: 1px dashed rgba(255, 248, 238, 0.65);
  border-right: 1px dashed rgba(255, 248, 238, 0.65);
  box-shadow: 0 1px 3px rgba(32, 37, 31, 0.14);
  pointer-events: none;
}
.panel-kicker {
  display: flex; justify-content: space-between;
  font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.2em; color: var(--muted);
  border-bottom: 1px solid var(--line);
  padding-bottom: 8px; margin-bottom: 14px;
}
.panel-title {
  margin: 0 0 4px;
  font-family: var(--font-display);
  font-size: 28px; font-weight: 700; letter-spacing: 0.12em; line-height: 1.2;
  color: var(--ink);
}
.panel-lead { margin: 0 0 16px; font-size: 12px; color: var(--muted); letter-spacing: 0.02em; }

.mode-switch {
  position: relative;
  display: grid; grid-template-columns: 1fr 1fr;
  background: var(--paper);
  border: 1px solid var(--line-strong);
  border-radius: 3px;
  padding: 3px;
  margin-bottom: 18px;
}
.mode-thumb {
  position: absolute; top: 3px; left: 3px;
  width: calc(50% - 3px); height: calc(100% - 6px);
  background: var(--ink); border-radius: 2px;
  transition: transform 0.4s var(--ease-out);
}
.mode-btn {
  position: relative; z-index: 1;
  display: flex; align-items: center; justify-content: center; gap: 6px;
  border: none; background: transparent; cursor: pointer;
  padding: 8px 6px;
  font-size: 12px; letter-spacing: 0.08em; color: var(--ink-3);
  transition: color 0.25s var(--ease-out);
}
.mode-btn.active { color: #fbf8f0; }
.mode-dot { width: 4px; height: 4px; border-radius: 50%; background: currentColor; }

.section-tag {
  display: flex; align-items: baseline; justify-content: space-between;
  margin: 18px 0 10px; padding-top: 12px;
  border-top: 1px solid var(--line);
}
.section-tag span { font-family: var(--font-display); font-size: 14px; letter-spacing: 0.1em; color: var(--ink); }
.section-tag i { font-family: var(--font-latin); font-style: normal; font-size: 9px; letter-spacing: 0.18em; color: var(--muted); }

.field { margin-bottom: 12px; }
.field-label {
  display: block;
  margin-bottom: 5px;
  font-size: 10.5px; font-weight: 600; letter-spacing: 0.08em; color: var(--ink-3);
}
.field-grid { display: grid; gap: 10px; }
.field-grid.two { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
.field-grid.two .field { margin-bottom: 2px; }

.chip-row { display: flex; flex-wrap: wrap; gap: 6px; }
.chip-row.presets { margin-top: 6px; }
.chip {
  border: 1px solid var(--line-strong);
  background: transparent;
  color: var(--ink-3);
  font-size: 11.5px; letter-spacing: 0.02em;
  padding: 4px 10px; border-radius: 2px;
  cursor: pointer;
  transition: background 0.2s var(--ease-out), color 0.2s var(--ease-out), border-color 0.2s var(--ease-out);
}
.chip:hover { border-color: var(--ink); color: var(--ink); }
.chip.on { background: var(--ink); border-color: var(--ink); color: #fbf8f0; }
.chip.preset { font-family: var(--font-latin); font-size: 10.5px; padding: 2px 8px; }
.chip.preset:hover { border-color: var(--vermilion); color: var(--vermilion); }
.chip.preset.on { background: transparent; border-color: var(--vermilion); color: var(--vermilion); }

.plan-btn {
  position: relative;
  overflow: hidden;
  width: 100%;
  margin-top: 8px;
  display: flex; align-items: center; justify-content: center; gap: 10px;
  border: 1px solid var(--ink);
  background: var(--ink);
  color: #fbf8f0;
  font-size: 14px; letter-spacing: 0.14em;
  padding: 14px 18px;
  border-radius: 3px;
  cursor: pointer;
  transition: border-color 0.35s var(--ease-out), transform 0.15s var(--ease-out);
}
.plan-btn::before {
  content: '';
  position: absolute; inset: 0;
  background: var(--vermilion);
  transform: translateY(101%);
  transition: transform 0.42s var(--ease-out);
}
.plan-btn:hover:not(:disabled)::before { transform: translateY(0); }
.plan-btn:hover:not(:disabled) { border-color: var(--vermilion); }
.plan-btn > * { position: relative; z-index: 1; }
.plan-btn:active:not(:disabled) { transform: translateY(1px); }
.plan-btn:disabled { cursor: wait; opacity: 0.94; }
.plan-arrow { font-style: normal; transition: transform 0.3s var(--ease-out); }
.plan-btn:hover .plan-arrow { transform: translateX(4px); }
.plan-btn-loading { display: inline-flex; align-items: center; }
.btn-spinner {
  width: 13px; height: 13px; margin-right: 8px;
  border-radius: 50%;
  border: 1.5px solid rgba(251, 248, 240, 0.35);
  border-top-color: #fbf8f0;
  animation: spin-slow 0.8s linear infinite;
  display: inline-block;
}
.plan-footnote { margin: 9px 0 0; text-align: center; font-size: 10.5px; color: var(--muted); letter-spacing: 0.05em; }

/* ---------- 右：手记 ---------- */
.journal-panel {
  position: relative;
  min-height: 640px;
  background: var(--paper-2);
  border: 1px solid var(--line);
  border-radius: 4px;
  padding: 22px 24px 26px;
  box-shadow: var(--shadow-sheet);
  overflow: hidden;
}
.journal-head {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 12px;
  padding-bottom: 12px; margin-bottom: 18px;
  border-bottom: 1px solid var(--line);
}
.eyebrow {
  display: block; margin-bottom: 4px;
  font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.22em; color: var(--muted);
}
.journal-head h2 {
  margin: 0;
  font-family: var(--font-display);
  font-size: 24px; font-weight: 700; letter-spacing: 0.12em; line-height: 1.1;
  color: var(--ink);
}
.journal-tools { display: flex; align-items: center; gap: 10px; }
.ghost-btn {
  border: 1px solid var(--line-strong);
  background: transparent;
  color: var(--ink-2);
  font-size: 11.5px; letter-spacing: 0.06em;
  padding: 6px 11px; border-radius: 2px;
  cursor: pointer;
  transition: background 0.25s var(--ease-out), color 0.25s var(--ease-out), border-color 0.25s var(--ease-out);
}
.ghost-btn:hover { background: var(--ink); border-color: var(--ink); color: #fbf8f0; }
.engine-stamp {
  font-size: 10px; letter-spacing: 0.08em;
  padding: 4px 8px;
  border: 1px solid var(--vermilion);
  color: var(--vermilion);
  border-radius: 2px;
  transform: rotate(-2deg);
  white-space: nowrap;
}

/* 加载遮罩 */
.loading-veil {
  position: absolute; inset: 0; z-index: 6;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 16px;
  background: rgba(250, 246, 236, 0.92);
  backdrop-filter: blur(2px);
  animation: fade-in 0.25s var(--ease-out);
}
.loader-route { width: min(340px, 72%); height: auto; }
.loader-route path { stroke-dasharray: 6 8; animation: dash-flow 2.2s linear infinite; }
.loader-compass { transform-box: fill-box; transform-origin: center; animation: spin-slow 6s linear infinite; }
.loading-stage { font-family: var(--font-display); font-size: 16px; letter-spacing: 0.1em; color: var(--ink); }
.loading-sub { font-size: 11px; color: var(--muted); letter-spacing: 0.08em; }

/* 空状态 */
.welcome {
  display: grid;
  grid-template-columns: 1.02fr 1fr;
  gap: 32px;
  align-items: center;
  align-content: center;
  min-height: 500px;
  padding: 12px 10px;
}
.welcome-art-wrap { position: relative; }
.welcome-art {
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow: hidden;
  box-shadow: var(--shadow-sheet);
  transform: rotate(-1.2deg);
  animation: rise-in 0.7s var(--ease-out) both;
}
.welcome-art svg { width: 100%; height: auto; display: block; }
.welcome-stamp {
  position: absolute; right: -14px; bottom: -16px;
  width: 72px; height: 72px; border-radius: 50%;
  display: grid; place-items: center;
  text-align: center;
  border: 2px solid var(--vermilion);
  color: var(--vermilion);
  background: rgba(250, 246, 236, 0.93);
  font-family: var(--font-display); font-size: 14px; font-weight: 700; line-height: 1.15; letter-spacing: 0.1em;
  transform: rotate(8deg);
  animation: float-y 5s ease-in-out infinite;
}
.welcome-copy { animation: rise-in 0.7s var(--ease-out) 0.08s both; }
.welcome-copy h3 {
  margin: 0 0 14px;
  font-family: var(--font-display);
  font-size: clamp(32px, 4vw, 44px);
  font-weight: 700; line-height: 1.2; letter-spacing: 0.08em;
  color: var(--ink);
}
.welcome-copy h3 em {
  font-style: normal;
  color: var(--vermilion);
  background: linear-gradient(transparent 70%, rgba(201, 150, 63, 0.34) 70%);
}
.welcome-copy p {
  margin: 0 0 22px;
  max-width: 34em;
  font-size: 13px; line-height: 1.9; color: var(--ink-3);
}
.how { list-style: none; margin: 0; padding: 0; border-top: 1px solid var(--line); }
.how li {
  display: flex; align-items: baseline; gap: 14px;
  padding: 10px 0;
  border-bottom: 1px solid var(--line);
  font-size: 12.5px; color: var(--ink-2);
}
.how b { font-family: var(--font-latin); font-size: 11px; letter-spacing: 0.1em; color: var(--vermilion); }

/* 封面 */
.plan-cover {
  position: relative;
  height: 178px;
  margin-bottom: 18px;
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow: hidden;
  animation: fade-in 0.6s var(--ease-out) both;
}
.plan-cover-art { position: absolute; inset: -3%; }
.plan-cover-art svg { width: 100%; height: 100%; display: block; animation: cover-pan 16s ease-in-out infinite alternate; }
@keyframes cover-pan {
  from { transform: scale(1.01) translateX(-0.8%); }
  to { transform: scale(1.05) translateX(0.8%); }
}
.cover-scrim {
  position: absolute; inset: 0;
  background:
    linear-gradient(90deg, rgba(24, 28, 23, 0.74) 0%, rgba(24, 28, 23, 0.3) 48%, rgba(24, 28, 23, 0) 74%),
    linear-gradient(0deg, rgba(24, 28, 23, 0.4), transparent 58%);
}
.cover-copy { position: absolute; left: 24px; bottom: 20px; color: #fbf8f0; }
.cover-kicker { font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.24em; opacity: 0.82; }
.cover-copy h3 {
  margin: 4px 0 3px;
  font-family: var(--font-display);
  font-size: 34px; font-weight: 700; letter-spacing: 0.16em; line-height: 1.1;
  text-shadow: 0 2px 12px rgba(0, 0, 0, 0.28);
}
.cover-copy p { margin: 0; font-size: 11.5px; letter-spacing: 0.08em; color: rgba(251, 248, 240, 0.86); }
.cover-mark {
  position: absolute; top: 14px; right: 16px;
  writing-mode: vertical-rl;
  font-family: var(--font-display); font-size: 11px; letter-spacing: 0.32em;
  color: rgba(251, 248, 240, 0.78);
  border-right: 1px solid rgba(251, 248, 240, 0.4);
  padding-right: 5px;
}

/* 概览与预算环 */
.summary {
  display: flex; align-items: center; justify-content: space-between; gap: 26px;
  padding-bottom: 18px; margin-bottom: 6px;
  border-bottom: 1px dashed var(--line-strong);
}
.summary-copy h2 {
  margin: 0 0 8px;
  font-family: var(--font-display);
  font-size: 23px; font-weight: 700; letter-spacing: 0.04em; line-height: 1.35;
  color: var(--ink);
}
.summary-copy p { margin: 0 0 12px; max-width: 46em; font-size: 12.5px; line-height: 1.85; color: var(--ink-3); }
.meta-line { display: flex; flex-wrap: wrap; font-size: 11.5px; color: var(--ink-2); }
.meta-line span { display: inline-flex; align-items: center; }
.meta-line span + span::before { content: '/'; margin: 0 8px; color: var(--line-strong); }
.meta-line .is-red { color: var(--vermilion); }
.meta-line .is-over { color: var(--danger); font-weight: 600; }

.budget-dial { position: relative; width: 122px; flex-shrink: 0; text-align: center; }
.dial-ring { width: 104px; height: 104px; display: block; margin: 0 auto; transform: rotate(-90deg); }
.dial-track { fill: none; stroke: var(--paper-3); stroke-width: 5; }
.dial-fill {
  fill: none; stroke: var(--vermilion); stroke-width: 5; stroke-linecap: round;
  stroke-dasharray: 100;
  stroke-dashoffset: calc(100 - var(--ring-p, 0));
  transition: --ring-p 1.1s var(--ease-out);
}
.dial-center {
  position: absolute; top: 0; left: 50%; transform: translateX(-50%);
  width: 104px; height: 104px;
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px;
}
.dial-center b { font-family: var(--font-latin); font-size: 21px; line-height: 1; color: var(--ink); }
.dial-center small { font-size: 9px; letter-spacing: 0.08em; color: var(--muted); }
.dial-total { margin-top: 5px; font-size: 11.5px; color: var(--muted); white-space: nowrap; }
.dial-total b { font-family: var(--font-latin); font-size: 13px; color: var(--ink); margin-left: 2px; }
.dial-total em { font-style: normal; font-size: 10px; color: var(--muted); }

/* Tabs */
.journal-tabs .el-tabs__header { margin-bottom: 18px; }
.journal-tabs .el-tabs__nav-wrap::after { height: 1px; background: var(--line); }
.journal-tabs .el-tabs__active-bar { background: var(--vermilion); height: 2px; }
.journal-tabs .el-tabs__item {
  height: 42px;
  padding: 0 17px;
  font-size: 12.5px; letter-spacing: 0.05em; color: var(--muted);
  transition: color 0.25s var(--ease-out);
}
.journal-tabs .el-tabs__item:hover { color: var(--ink); }
.journal-tabs .el-tabs__item.is-active { color: var(--ink); font-weight: 700; }
.tab-label { display: inline-flex; align-items: baseline; gap: 6px; }
.tab-label i { font-family: var(--font-latin); font-style: normal; font-size: 9px; letter-spacing: 0.08em; color: var(--muted); }
.journal-tabs .el-tabs__item.is-active .tab-label i { color: var(--vermilion); }

/* 每日行程 */
.day-list { display: flex; flex-direction: column; gap: 18px; }
.day-sheet {
  background: var(--paper-2);
  border: 1px solid var(--line);
  border-radius: 4px;
  overflow: hidden;
  animation: rise-in 0.55s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 70ms);
}
.day-head {
  display: flex; align-items: center; gap: 14px;
  padding: 12px 16px;
  background: var(--paper);
  border-bottom: 1px solid var(--line);
}
.day-badge {
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  min-width: 46px; padding-right: 14px;
  border-right: 1px solid var(--line-strong);
}
.day-badge small { font-family: var(--font-latin); font-size: 8px; letter-spacing: 0.2em; color: var(--muted); }
.day-badge b { font-family: var(--font-latin); font-size: 24px; font-weight: 400; line-height: 1.1; color: var(--vermilion); }
.day-title { flex: 1; min-width: 0; }
.day-title h3 { margin: 0 0 2px; font-family: var(--font-display); font-size: 16px; letter-spacing: 0.05em; color: var(--ink); }
.day-title p { margin: 0; font-size: 11px; color: var(--muted); }
.load-meter { width: 96px; text-align: right; flex-shrink: 0; }
.load-meter span { display: block; margin-bottom: 4px; font-size: 10px; color: var(--muted); }
.meter { height: 3px; background: var(--line); border-radius: 2px; overflow: hidden; }
.meter i { display: block; height: 100%; background: var(--pine); border-radius: 2px; transition: width 0.8s var(--ease-out); }

.schedule { padding: 2px 16px; }
.slot-row {
  display: grid;
  grid-template-columns: 62px 132px minmax(0, 1fr);
  gap: 14px;
  align-items: center;
  padding: 13px 0;
  border-bottom: 1px dashed var(--line);
  animation: rise-in 0.5s var(--ease-out) both;
  animation-delay: calc(var(--si, 0) * 80ms);
}
.slot-row:last-child { border-bottom: none; }
.slot-time {
  display: flex; flex-direction: column; gap: 1px;
  padding-left: 10px;
  border-left: 2px solid var(--vermilion);
}
.slot-time b { font-family: var(--font-latin); font-size: 13px; font-weight: 400; color: var(--ink); letter-spacing: 0.02em; }
.slot-time span { font-size: 10px; letter-spacing: 0.12em; color: var(--muted); }
.slot-art {
  width: 132px; aspect-ratio: 16 / 10;
  border: 1px solid var(--line); border-radius: 3px;
  overflow: hidden; background: var(--paper-3);
}
.slot-art svg { width: 100%; height: 100%; display: block; transition: transform 0.6s var(--ease-out); }
.slot-row:hover .slot-art svg { transform: scale(1.06); }
.slot-main { min-width: 0; }
.slot-top { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; }
.slot-top b {
  font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.03em; color: var(--ink);
  transition: color 0.25s var(--ease-out);
}
.slot-row:hover .slot-top b { color: var(--vermilion); }
.slot-cost { flex-shrink: 0; font-family: var(--font-latin); font-size: 11px; color: var(--ink-3); white-space: nowrap; }
.slot-note {
  margin: 4px 0 6px;
  font-size: 12px; line-height: 1.65; color: var(--ink-3);
  display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden;
}
.slot-meta { display: flex; gap: 12px; font-size: 10.5px; color: var(--muted); letter-spacing: 0.02em; }
.slot-row.empty { grid-template-columns: 62px minmax(0, 1fr); }
.slot-empty {
  display: flex; align-items: baseline; gap: 8px;
  padding: 12px 14px;
  border: 1px dashed var(--line-strong); border-radius: 3px;
  font-size: 11.5px; color: var(--muted);
}
.slot-empty span { font-family: var(--font-display); font-size: 12px; letter-spacing: 0.1em; color: var(--ochre); }
.day-foot {
  display: flex; flex-wrap: wrap; gap: 8px 20px;
  padding: 11px 16px;
  border-top: 1px solid var(--line);
  background: var(--paper);
  font-size: 11px; color: var(--ink-3);
}
.day-foot span { display: inline-flex; align-items: baseline; gap: 6px; line-height: 1.6; }
.day-foot i {
  flex-shrink: 0;
  font-style: normal; font-family: var(--font-display); font-size: 10px; color: var(--vermilion);
  border: 1px solid currentColor; border-radius: 2px; padding: 0 3px; line-height: 1.4;
}

/* 思考过程 */
.engine-line { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 12px; }
.pill {
  font-size: 10.5px; letter-spacing: 0.06em;
  padding: 3px 9px; border-radius: 2px;
  border: 1px solid var(--line-strong); color: var(--ink-3); background: var(--paper);
}
.pill.dark { background: var(--ink); border-color: var(--ink); color: #fbf8f0; }
.pill.warn { border-color: var(--ochre); color: #8a6420; background: #f7eedb; }
.pill.danger { border-color: var(--danger); color: var(--danger); }
.engine-desc {
  margin: 0 0 14px; padding: 10px 12px;
  border-left: 2px solid var(--line-strong);
  background: var(--paper);
  font-size: 12px; line-height: 1.75; color: var(--muted);
}
.reasoning-note {
  position: relative;
  margin-bottom: 16px;
  padding: 13px 16px 13px 40px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-left: 3px solid var(--vermilion);
  border-radius: 2px;
  font-size: 12.5px; line-height: 1.8; color: var(--ink-2);
}
.reasoning-note::before {
  content: '“';
  position: absolute; left: 12px; top: 5px;
  font-family: var(--font-latin); font-size: 30px; line-height: 1; color: var(--vermilion); opacity: 0.5;
}
.reasoning-note b { font-family: var(--font-display); letter-spacing: 0.05em; color: var(--ink); }
.sub-head { display: flex; align-items: baseline; gap: 8px; margin: 16px 0 9px; font-size: 11.5px; color: var(--muted); }
.sub-head b { font-family: var(--font-display); font-size: 14px; letter-spacing: 0.06em; color: var(--ink); }

.tool-entry {
  border: 1px solid var(--line); border-radius: 3px;
  background: var(--paper-2); margin-bottom: 7px; overflow: hidden;
}
.tool-entry summary {
  display: flex; align-items: center; gap: 8px;
  padding: 9px 12px; cursor: pointer; list-style: none;
  font-size: 11.5px;
}
.tool-entry summary::-webkit-details-marker { display: none; }
.tool-entry summary::after {
  content: '+'; margin-left: auto;
  font-family: var(--font-latin); font-size: 14px; color: var(--muted);
  transition: transform 0.25s var(--ease-out);
}
.tool-entry[open] summary::after { transform: rotate(45deg); }
.tool-status { font-size: 10px; letter-spacing: 0.04em; padding: 1px 6px; border-radius: 2px; border: 1px solid var(--success); color: var(--success); white-space: nowrap; }
.tool-status.fail { border-color: var(--danger); color: var(--danger); }
.tool-name { font-family: var(--font-latin); font-size: 11.5px; color: var(--ink); white-space: nowrap; }
.tool-args { font-family: ui-monospace, 'SFMono-Regular', Consolas, monospace; font-size: 10px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 55%; }
.tool-result {
  margin: 0; padding: 10px 12px;
  border-top: 1px solid var(--line);
  background: var(--paper);
  white-space: pre-wrap; word-break: break-all;
  font-family: ui-monospace, 'SFMono-Regular', Consolas, monospace;
  font-size: 10.5px; line-height: 1.65; color: var(--ink-3);
  max-height: 190px; overflow: auto;
}

.steps { display: flex; flex-direction: column; gap: 10px; }
.step-item {
  display: flex; gap: 14px;
  padding: 12px 14px;
  border: 1px solid var(--line); border-radius: 3px;
  background: var(--paper-2);
  animation: rise-in 0.45s var(--ease-out) both;
}
.step-round { flex-shrink: 0; width: 58px; padding-top: 2px; font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.08em; color: var(--muted); }
.step-body { flex: 1; min-width: 0; }
.step-phase { display: inline-block; margin-bottom: 5px; padding: 1px 7px; border-radius: 2px; font-size: 10px; letter-spacing: 0.08em; background: var(--paper-3); color: var(--ink-2); }
.step-phase[data-phase="行动"] { background: #f3e3d2; color: #8a541f; }
.step-phase[data-phase="思考"] { background: #e4ece8; color: var(--pine); }
.step-phase[data-phase="修正"] { background: #f6ddd6; color: var(--danger); }
.step-phase[data-phase="完成"] { background: #e3ede4; color: var(--success); }
.step-body p { margin: 3px 0; font-size: 12px; line-height: 1.7; color: var(--ink-3); }
.step-body p b { color: var(--ink-2); font-weight: 600; }

/* 预算 */
.budget-sheet { border: 1px solid var(--line); border-radius: 4px; background: var(--paper-2); overflow: hidden; }
.budget-row {
  display: grid; grid-template-columns: minmax(0, 1fr) 96px 110px; gap: 14px; align-items: start;
  padding: 13px 16px;
  border-bottom: 1px dashed var(--line);
  animation: rise-in 0.45s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 45ms);
}
.budget-row.head {
  padding: 9px 16px;
  background: var(--paper);
  border-bottom: 1px solid var(--line);
  font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.18em; color: var(--muted);
  animation: none;
}
.budget-row.head span:last-child { text-align: right; }
.budget-cat b { display: block; font-family: var(--font-display); font-size: 14px; letter-spacing: 0.05em; color: var(--ink); }
.budget-cat p { margin: 3px 0 0; font-size: 11px; line-height: 1.6; color: var(--muted); }
.source-pill {
  justify-self: start;
  font-size: 10px; letter-spacing: 0.04em; white-space: nowrap;
  padding: 2px 7px; border-radius: 2px;
  border: 1px solid var(--line-strong); color: var(--ink-3);
}
.source-pill[data-src="tuniu"], .source-pill[data-src="rerank"], .source-pill[data-src="hybrid"] { border-color: var(--success); color: var(--success); }
.source-pill[data-src="vector"], .source-pill[data-src="keyword"] { border-color: var(--pine); color: var(--pine); }
.budget-amt { text-align: right; white-space: nowrap; font-family: var(--font-latin); font-size: 15px; color: var(--ink); }
.budget-foot {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 14px 16px;
  background: var(--paper);
}
.budget-foot > div { display: flex; align-items: baseline; gap: 8px; flex-wrap: wrap; }
.budget-foot span { font-size: 11px; color: var(--muted); }
.budget-foot b { font-family: var(--font-latin); font-size: 22px; font-weight: 400; color: var(--vermilion); }
.budget-foot em { font-style: normal; font-size: 11px; color: var(--muted); }
.verdict { font-size: 11px; padding: 3px 9px; border: 1px solid var(--success); color: var(--success); border-radius: 2px; }
.verdict.over { border-color: var(--danger); color: var(--danger); }

/* 贴士 */
.tips-list { list-style: none; margin: 0; padding: 0; }
.tips-list li {
  display: flex; align-items: flex-start; gap: 16px;
  padding: 14px 4px;
  border-bottom: 1px dashed var(--line);
  animation: rise-in 0.45s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 50ms);
}
.tips-list li span { flex-shrink: 0; padding-top: 2px; font-family: var(--font-latin); font-size: 12px; letter-spacing: 0.06em; color: var(--vermilion); }
.tips-list p { margin: 0; font-size: 12.5px; line-height: 1.8; color: var(--ink-2); }

/* 知识来源 */
.rag-tags { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 12px; }
.rag-tag {
  display: inline-block;
  font-size: 10.5px; letter-spacing: 0.03em;
  padding: 2px 8px; border: 1px solid var(--line-strong); border-radius: 2px;
  color: var(--ink-3); background: var(--paper);
}
.rag-note { margin: 0 0 14px; font-size: 11.5px; color: var(--muted); }
.hit-list { display: flex; flex-direction: column; gap: 8px; }
.hit-card {
  padding: 11px 13px;
  border: 1px solid var(--line); border-radius: 3px;
  background: var(--paper-2);
  animation: rise-in 0.45s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 40ms);
}
.hit-head { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; font-size: 10.5px; color: var(--muted); }
.hit-head b { font-family: var(--font-display); font-size: 12px; color: var(--ink); letter-spacing: 0.03em; }
.hit-head .rag-tag { margin: 0; }
.hit-score { margin-left: auto; display: flex; align-items: center; gap: 6px; font-family: var(--font-latin); font-size: 10px; color: var(--muted); }
.hit-bar { width: 64px; height: 3px; background: var(--line); border-radius: 2px; overflow: hidden; }
.hit-bar i { display: block; height: 100%; background: var(--pine); }
.hit-card p { margin: 0; font-size: 11.5px; line-height: 1.7; color: var(--ink-3); display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }

/* 二次修改 */
.revision { margin-top: 22px; padding-top: 16px; border-top: 1px solid var(--line); }
.revision-head { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin-bottom: 12px; }
.revision-head h3 { margin: 0; font-family: var(--font-display); font-size: 18px; letter-spacing: 0.1em; color: var(--ink); }
.seg-mini { display: flex; border: 1px solid var(--line-strong); border-radius: 2px; overflow: hidden; }
.seg-mini button {
  border: none; background: transparent; cursor: pointer;
  padding: 5px 12px;
  font-size: 11px; letter-spacing: 0.06em; color: var(--muted);
  transition: background 0.2s var(--ease-out), color 0.2s var(--ease-out);
}
.seg-mini button + button { border-left: 1px solid var(--line-strong); }
.seg-mini button.on { background: var(--ink); color: #fbf8f0; }

.chat-window {
  display: flex; flex-direction: column; gap: 10px;
  min-height: 92px; max-height: 240px; overflow-y: auto;
  padding: 14px; margin-bottom: 10px;
  background: var(--paper);
  border: 1px solid var(--line); border-radius: 3px;
}
.chat-empty { flex: 1; display: flex; flex-wrap: wrap; gap: 6px; align-content: center; justify-content: center; }
.chat-prompt { font-size: 11.5px; color: var(--ink-3); background: var(--paper-2); border: 1px solid var(--line); border-radius: 2px; padding: 4px 9px; }
.chat-msg { display: flex; align-items: flex-start; gap: 10px; font-size: 12px; line-height: 1.65; animation: rise-in 0.35s var(--ease-out) both; }
.chat-msg b { flex-shrink: 0; width: 28px; padding-top: 2px; font-family: var(--font-display); font-size: 10.5px; letter-spacing: 0.06em; color: var(--muted); }
.chat-msg p { margin: 0; max-width: 85%; padding: 7px 11px; background: var(--paper-2); border: 1px solid var(--line); border-radius: 2px; color: var(--ink-2); }
.chat-msg.user { flex-direction: row-reverse; }
.chat-msg.user b { color: var(--vermilion); }
.chat-msg.user p { background: var(--ink); border-color: var(--ink); color: #fbf8f0; }
.chat-msg.assistant b { color: var(--vermilion); }
.chat-typing { display: flex; gap: 4px; padding: 4px 0 2px 38px; }
.chat-typing span { width: 5px; height: 5px; border-radius: 50%; background: var(--muted); animation: bounce-dot 1.1s infinite ease-in-out; }
.chat-typing span:nth-child(2) { animation-delay: 0.15s; }
.chat-typing span:nth-child(3) { animation-delay: 0.3s; }
@keyframes bounce-dot {
  0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
  40% { transform: translateY(-4px); opacity: 1; }
}
.chat-compose { display: flex; gap: 8px; align-items: stretch; }
.chat-compose .el-input { flex: 1; }
.ink-btn {
  border: 1px solid var(--ink);
  background: var(--ink);
  color: #fbf8f0;
  font-size: 12px; letter-spacing: 0.1em;
  padding: 8px 16px; border-radius: 2px;
  cursor: pointer; white-space: nowrap;
  transition: background 0.25s var(--ease-out), border-color 0.25s var(--ease-out), transform 0.1s;
}
.ink-btn:hover { background: var(--vermilion); border-color: var(--vermilion); }
.ink-btn:active { transform: translateY(1px); }
.ink-btn:disabled { opacity: 0.55; cursor: not-allowed; }
.ink-btn.small { padding: 0 16px; }
.modify-bar { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.muted { color: var(--muted); font-size: 12px; }

/* ---------- Element Plus 控件皮肤 ---------- */
.el-input__wrapper,
.el-select__wrapper {
  min-height: 32px;
  background: var(--paper-2) !important;
  box-shadow: 0 0 0 1px var(--line-strong) inset !important;
  border-radius: 2px !important;
  transition: box-shadow 0.2s var(--ease-out);
}
.el-input__wrapper:hover,
.el-select__wrapper:hover { box-shadow: 0 0 0 1px var(--ink-3) inset !important; }
.el-input__wrapper.is-focus,
.el-select__wrapper.is-focused { box-shadow: 0 0 0 1px var(--ink) inset !important; }
.el-input__inner { font-size: 12.5px; color: var(--ink); }
.el-textarea__inner {
  background: var(--paper-2) !important;
  box-shadow: 0 0 0 1px var(--line-strong) inset !important;
  border-radius: 2px !important;
  font-family: var(--font-body); font-size: 12.5px; color: var(--ink);
}
.el-textarea__inner:focus { box-shadow: 0 0 0 1px var(--ink) inset !important; }
.el-input-number { width: 100%; }
.el-input-number .el-input__wrapper { padding-left: 8px; padding-right: 8px; }
.el-input-number__decrease,
.el-input-number__increase {
  background: var(--paper) !important;
  color: var(--ink-3) !important;
  border-color: var(--line) !important;
}
.el-input-number__decrease:hover,
.el-input-number__increase:hover { color: var(--vermilion) !important; }
.el-input-number.is-controls-right .el-input__wrapper { padding-right: 34px; }
.el-date-editor.el-input { width: 100%; }

.el-button { font-family: var(--font-body); border-radius: 2px; letter-spacing: 0.04em; }
.el-button--primary {
  background: var(--ink) !important;
  border-color: var(--ink) !important;
  color: #fbf8f0 !important;
  box-shadow: none !important;
}
.el-button--primary:hover { background: var(--vermilion) !important; border-color: var(--vermilion) !important; }
.el-button--primary.is-disabled { opacity: 0.5; }

.el-popper.is-light { background: var(--paper-2); border-color: var(--line-strong); }
.el-select-dropdown__item { font-size: 12.5px; }
.el-select-dropdown__item.is-selected { color: var(--vermilion); font-weight: 600; }
.el-select-dropdown__item.is-hovering { background: var(--paper); }
.el-picker-panel { background: var(--paper-2); }
.el-progress-bar__outer { background: var(--paper-3) !important; }
.el-progress-bar__inner { background: var(--pine); }

.el-drawer { background: var(--paper-2) !important; }
.el-drawer__header {
  margin-bottom: 0;
  padding: 20px 22px 14px;
  border-bottom: 1px solid var(--line);
  color: var(--ink);
  font-family: var(--font-display);
  font-size: 18px; font-weight: 700; letter-spacing: 0.12em;
}
.el-drawer__body { padding: 8px 22px 22px; }

.drawer-empty { padding: 36px 10px; text-align: center; font-size: 12px; color: var(--muted); }
.history-item {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 14px 2px;
  border-bottom: 1px dashed var(--line);
  animation: rise-in 0.4s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 35ms);
}
.history-no { display: block; margin-bottom: 3px; font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.14em; color: var(--muted); }
.history-body b { display: block; font-family: var(--font-display); font-size: 14px; letter-spacing: 0.03em; line-height: 1.4; color: var(--ink); }
.history-body p { margin: 4px 0 0; font-size: 10.5px; color: var(--muted); }
.history-actions { display: flex; gap: 6px; flex-shrink: 0; }
.mini-btn {
  border: 1px solid var(--line-strong); background: transparent; cursor: pointer;
  font-size: 11px; padding: 4px 10px; border-radius: 2px; color: var(--ink-2);
  transition: background 0.2s var(--ease-out), color 0.2s var(--ease-out), border-color 0.2s var(--ease-out);
}
.mini-btn:hover { border-color: var(--ink); color: var(--ink); }
.mini-btn.solid { background: var(--ink); border-color: var(--ink); color: #fbf8f0; }
.mini-btn.solid:hover { background: var(--vermilion); border-color: var(--vermilion); }

/* 评测台 */
.el-dialog { background: var(--paper-2); border-radius: 4px; }
.el-dialog__header { margin-right: 0; padding: 20px 22px 12px; border-bottom: 1px solid var(--line); }
.el-dialog__title { font-family: var(--font-display); font-size: 18px; font-weight: 700; letter-spacing: 0.08em; color: var(--ink); }
.el-dialog__body { padding: 16px 22px 22px; }
.eval-lead { margin: 0 0 14px; font-size: 12px; line-height: 1.75; color: var(--muted); }
.eval-control { background: var(--paper); border: 1px solid var(--line); border-radius: 3px; padding: 12px 14px; margin-bottom: 16px; }
.eval-control-row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; margin-bottom: 8px; }
.eval-control-row:last-child { margin-bottom: 0; }
.eval-label { width: 60px; flex-shrink: 0; font-size: 12px; font-weight: 600; color: var(--ink-2); }
.eval-hint { font-size: 11px; color: var(--muted); }
.eval-summary { display: flex; gap: 24px; align-items: stretch; margin-bottom: 14px; }
.eval-score-box {
  width: 170px; flex-shrink: 0; text-align: center;
  padding: 16px 10px;
  background: var(--paper);
  border: 1px solid var(--line); border-radius: 3px;
}
.eval-score { font-family: var(--font-latin); font-size: 42px; line-height: 1; }
.eval-score-label { margin-top: 8px; font-size: 12px; color: var(--ink-2); letter-spacing: 0.06em; }
.eval-score-sub { margin-top: 4px; font-size: 11px; color: var(--muted); }
.eval-dims { flex: 1; display: grid; grid-template-columns: repeat(2, 1fr); gap: 10px 18px; align-content: center; }
.eval-dim-head { display: flex; justify-content: space-between; margin-bottom: 4px; font-size: 12px; color: var(--ink-2); }
.eval-dim-head b { font-family: var(--font-latin); font-size: 13px; }
.eval-meta-line { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-bottom: 12px; }
.eval-meta-line .rag-tag { margin: 0; }
.eval-table { font-size: 12px; --el-table-border-color: var(--line); --el-table-header-bg-color: var(--paper); --el-table-row-hover-bg-color: var(--paper); --el-table-bg-color: transparent; --el-table-tr-bg-color: transparent; }
.eval-metrics { background: var(--paper); padding: 8px 12px; }
.eval-metric-row { display: flex; align-items: center; gap: 10px; padding: 4px 0; font-size: 12px; }
.eval-metric-score { width: 42px; text-align: center; flex-shrink: 0; }
.eval-metric-name { width: 90px; flex-shrink: 0; color: var(--ink-2); }
.eval-metric-detail { color: var(--ink-3); line-height: 1.5; }
.eval-error { color: var(--danger); font-size: 12px; margin-top: 6px; }
.eval-empty { padding: 40px 10px; text-align: center; font-size: 12px; color: var(--muted); }

/* ---------- 响应式 ---------- */
@media (max-width: 1160px) {
  .workspace { grid-template-columns: 348px minmax(0, 1fr); gap: 20px; padding: 22px 20px 48px; }
  .site-head-inner { padding: 12px 20px; }
}
@media (max-width: 980px) {
  .workspace { grid-template-columns: 1fr; }
  .journal-panel { min-height: 520px; }
  .welcome { min-height: 0; grid-template-columns: 1fr; gap: 24px; padding: 10px 0 6px; }
  .welcome-art-wrap { max-width: 520px; }
}
@media (max-width: 680px) {
  .site-head-inner { flex-direction: column; align-items: flex-start; gap: 10px; padding: 12px 14px; }
  .head-actions { gap: 16px; }
  .brand-en { display: none; }
  .workspace { padding: 16px 12px 40px; gap: 16px; }
  .notes-panel, .journal-panel { padding: 18px 14px; }
  .journal-head { flex-wrap: wrap; align-items: flex-start; }
  .plan-cover { height: 150px; }
  .cover-copy { left: 16px; bottom: 14px; }
  .cover-copy h3 { font-size: 27px; }
  .summary { flex-direction: column; align-items: flex-start; gap: 14px; }
  .budget-dial { align-self: center; }
  .slot-row { grid-template-columns: 1fr; gap: 8px; padding: 14px 0; }
  .slot-row.empty { grid-template-columns: 1fr; }
  .slot-time { flex-direction: row; align-items: baseline; gap: 8px; border-left: none; border-bottom: 1px solid var(--line); padding: 0 0 4px; }
  .slot-art { width: 100%; aspect-ratio: 16 / 8; }
  .day-head { flex-wrap: wrap; }
  .load-meter { width: 100%; text-align: left; }
  .budget-row { grid-template-columns: minmax(0, 1fr) auto; gap: 8px; }
  .budget-row.head span:nth-child(2) { display: none; }
  .budget-row .source-pill { display: none; }
  .budget-foot { align-items: flex-start; }
  .eval-summary { flex-direction: column; }
  .eval-score-box { width: 100%; }
  .eval-dims { grid-template-columns: 1fr; }
  .journal-tools { width: 100%; justify-content: space-between; }
  .chat-compose { flex-wrap: wrap; }
  .ink-btn.small { padding: 9px 16px; }
}
</style>
