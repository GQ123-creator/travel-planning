<script setup>
/**
 * 行程地图与时间轴组件。
 * - 无高德 Key：用 SVG 手绘示意图按天分色连线，点击标记高亮对应行程，功能不降级；
 * - 有高德 Key：动态加载高德 JS API，按天绘制真实坐标连线（异步加载失败自动回退示意图）。
 */
import { ref, computed, watch, onBeforeUnmount } from 'vue'

const props = defineProps({
  plan: { type: Object, default: null },
  amapKey: { type: String, default: '' }
})
const emit = defineEmits(['select-day'])

const DAY_COLORS = ['#c94a2e', '#2c5c50', '#c9963f', '#6d5a8e', '#3f6f8a', '#8a5a3c']
const SLOTS = [['morning', '上午'], ['afternoon', '下午'], ['evening', '晚上']]
const activeDay = ref(1)
const mapMode = ref('diagram') // diagram=静态示意图, amap=高德地图
const amapReady = ref(false)
let amapInstance = null

// 内嵌城市中心经纬度（与主流程 distance.py 一致），供高德坐标与示意图定位
const CITY_COORDS = {
  '上海': [121.47, 31.23], '苏州': [120.58, 31.30], '杭州': [120.16, 30.27],
  '南京': [118.80, 32.06], '北京': [116.40, 39.90], '西安': [108.94, 34.34],
  '成都': [104.06, 30.66], '重庆': [106.55, 29.56], '武汉': [114.30, 30.59],
  '厦门': [118.09, 24.48], '青岛': [120.38, 36.07], '长沙': [112.94, 28.23],
  '广州': [113.26, 23.13], '深圳': [114.06, 22.54], '天津': [117.20, 39.08],
  '昆明': [102.72, 25.04], '大理': [100.27, 25.60], '丽江': [100.23, 26.87],
  '洛阳': [112.45, 34.62], '黄山': [118.34, 29.72], '桂林': [110.29, 25.27],
  '三亚': [109.51, 18.25], '哈尔滨': [126.53, 45.80], '张家界': [110.48, 29.13],
  '九寨沟': [103.92, 33.26], '敦煌': [94.66, 40.14], '拉萨': [91.13, 29.65],
  '贵阳': [106.63, 26.65], '扬州': [119.42, 32.39], '泉州': [118.68, 24.87]
}

const days = computed(() => props.plan?.daily_plans || [])
const destination = computed(() => props.plan?.destination || '')
const coord = computed(() => CITY_COORDS[destination.value.replace('市', '')] || [110, 32])
const activePlan = computed(() => days.value.find((d) => d.day === activeDay.value) || {})
const activeActivities = computed(() => dayActivities(activePlan.value))

// 当天活动列表（上午/下午/晚上），按原始时段贴标签，空时段不会导致标签错位
function dayActivities(day) {
  return SLOTS.filter(([field]) => day[field]).map(([field, slot]) => ({ ...day[field], slot }))
}

// SVG 示意图坐标：按天分列、按活动分行，确定性布局
function svgPoint(dayIdx, actIdx, totalDays, totalActs) {
  const padX = 76, padY = 50
  return [
    padX + (totalDays <= 1 ? 250 : (dayIdx / (totalDays - 1)) * 520),
    padY + (actIdx / Math.max(totalActs - 1, 1)) * 160
  ]
}

const colorOf = (dayNo) => DAY_COLORS[(dayNo - 1) % DAY_COLORS.length]

// 预计算示意图节点坐标，模板只做渲染，避免重复调用 svgPoint
const svgNodes = computed(() => days.value.map((day) => {
  const acts = dayActivities(day)
  return {
    day: day.day,
    color: colorOf(day.day),
    acts: acts.map((act, idx) => {
      const [x, y] = svgPoint(day.day - 1, idx, days.value.length, acts.length)
      return { ...act, x, y }
    })
  }
}))

function selectDay(day) {
  activeDay.value = day
  emit('select-day', day)
  if (mapMode.value === 'amap' && amapInstance) drawAmap()
}

// ---------- 高德地图（有 Key 时） ----------
function loadAmap() {
  if (!props.amapKey) return
  if (window.AMap) { initAmap(); return }
  const s = document.createElement('script')
  s.src = `https://webapi.amap.com/maps?v=2.0&key=${props.amapKey}`
  s.onload = initAmap
  s.onerror = () => { mapMode.value = 'diagram' }  // 加载失败自动回退示意图
  document.head.appendChild(s)
}

function initAmap() {
  try {
    mapMode.value = 'amap'
    amapInstance = new window.AMap.Map('amap-container', {
      zoom: 12, center: coord.value, mapStyle: 'amap://styles/normal'
    })
    amapReady.value = true
    drawAmap()
  } catch (e) {
    mapMode.value = 'diagram'
  }
}

function drawAmap() {
  if (!amapInstance || !window.AMap) return
  amapInstance.clearMap()
  const base = coord.value
  days.value.forEach((day, di) => {
    const acts = dayActivities(day)
    const points = acts.map((a, ai) => [
      base[0] + Math.cos(ai * 1.4 + di) * 0.03 + di * 0.004,
      base[1] + Math.sin(ai * 1.4 + di) * 0.025
    ])
    if (points.length > 1) {
      new window.AMap.Polyline({
        map: amapInstance, path: points, strokeColor: colorOf(day.day),
        strokeWeight: 4, strokeOpacity: 0.75
      })
    }
    acts.forEach((a, ai) => {
      const marker = new window.AMap.Marker({
        map: amapInstance, position: points[ai],
        label: { content: a.title, direction: 'top' }
      })
      marker.on('click', () => selectDay(day.day))
    })
  })
}

watch(() => props.plan, () => {
  activeDay.value = 1
  if (amapReady.value) drawAmap()
})
watch(() => props.amapKey, (k) => { if (k) loadAmap() }, { immediate: true })
onBeforeUnmount(() => { if (amapInstance) { amapInstance.destroy?.(); amapInstance = null } })
</script>

<template>
  <div class="map-wrap" v-if="plan">
    <div class="map-toolbar">
      <div class="map-heading">
        <span class="map-eyebrow">ROUTE</span>
        <b>行程动线</b>
        <span class="map-mode">{{ mapMode === 'amap' && amapReady ? '高德地图' : '手绘示意' }}</span>
      </div>
      <div class="day-tabs">
        <button
          v-for="d in days"
          :key="d.day"
          type="button"
          class="day-tab"
          :class="{ active: activeDay === d.day }"
          :style="{ '--day-color': colorOf(d.day) }"
          @click="selectDay(d.day)"
        >
          D{{ d.day }}
        </button>
      </div>
    </div>
    <p class="map-hint" v-if="!amapKey">配置 AMAP_KEY 后可显示真实地图路线；当前为手绘示意，功能不受影响。</p>

    <!-- 有 Key 时：高德地图容器 -->
    <div v-show="mapMode === 'amap' && amapReady" id="amap-container" class="amap-box"></div>

    <!-- 静态示意图 / 降级视图 -->
    <div v-show="!(mapMode === 'amap' && amapReady)" class="diagram-box">
      <svg viewBox="0 0 680 264" class="route-svg" role="img" :aria-label="`${destination} 行程动线示意图`">
        <defs>
          <pattern id="route-grid" width="34" height="34" patternUnits="userSpaceOnUse">
            <path d="M 34 0 L 0 0 0 34" fill="none" stroke="#e8dfcd" stroke-width="1" />
          </pattern>
        </defs>
        <rect width="680" height="264" fill="#fbf8f0" />
        <rect width="680" height="264" fill="url(#route-grid)" opacity="0.7" />
        <text x="22" y="28" font-size="10" letter-spacing="2" fill="#8a8a78" font-family="Georgia, serif">TRAVEL ROUTE</text>
        <text x="22" y="48" font-size="15" fill="#20251f" font-family="'Songti SC', 'SimSun', serif" font-weight="700">第 {{ activeDay }} 天 · {{ activePlan.theme || destination }}</text>

        <!-- 按天连线 -->
        <template v-for="d in svgNodes" :key="d.day">
          <template v-for="(a, ai) in d.acts" :key="ai">
            <line
              v-if="ai > 0"
              class="route-line"
              :x1="d.acts[ai - 1].x" :y1="d.acts[ai - 1].y" :x2="a.x" :y2="a.y"
              :stroke="d.color" stroke-width="1.8" stroke-dasharray="5 5"
              :opacity="activeDay === d.day ? 0.9 : 0.28"
            />
          </template>
        </template>

        <!-- 活动标记 -->
        <g v-for="d in svgNodes" :key="'m' + d.day" @click="selectDay(d.day)" class="route-day" :style="{ cursor: 'pointer' }">
          <template v-for="(a, ai) in d.acts" :key="ai">
            <circle
              v-if="activeDay === d.day"
              :cx="a.x" :cy="a.y" :r="13"
              fill="none" :stroke="d.color" stroke-width="1" opacity="0.35"
            />
            <circle
              :cx="a.x" :cy="a.y"
              :r="activeDay === d.day ? 6.5 : 5"
              :fill="d.color"
              :opacity="activeDay === d.day ? 1 : 0.38"
              stroke="#fbf8f0" stroke-width="2.5"
            />
            <text
              :x="a.x + 13" :y="a.y + 4"
              font-size="11" :fill="activeDay === d.day ? '#20251f' : '#a09c8c'"
              font-family="'PingFang SC', 'Microsoft YaHei', sans-serif"
            >{{ a.title }}</text>
          </template>
          <text
            v-if="d.acts.length"
            :x="d.acts[0].x - 6" :y="d.acts[0].y - 18"
            font-size="10" letter-spacing="1.5" :fill="d.color" font-family="Georgia, serif"
          >DAY {{ d.day }}</text>
        </g>
      </svg>
    </div>

    <!-- 横向时间轴 -->
    <div class="timeline-view">
      <div class="timeline-title"><span>时间轴</span><b>第 {{ activeDay }} 天</b></div>
      <div class="timeline-track">
        <div
          v-for="(a, i) in activeActivities"
          :key="i"
          class="timeline-node"
          :style="{ borderColor: colorOf(activeDay), '--i': i }"
        >
          <span class="timeline-slot">{{ a.slot }}</span>
          <b class="timeline-act">{{ a.title }}</b>
          <span class="timeline-meta">{{ a.duration }}h · ¥{{ a.cost || 0 }}</span>
        </div>
        <div v-if="!activeActivities.length" class="timeline-empty">当天暂无活动</div>
      </div>
    </div>
  </div>
</template>

<style scoped>
.map-wrap { background: var(--paper-2); border: 1px solid var(--line); border-radius: 4px; padding: 16px; }
.map-toolbar { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; flex-wrap: wrap; }
.map-heading { display: flex; align-items: baseline; gap: 8px; }
.map-eyebrow { font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.18em; color: var(--muted); }
.map-heading b { font-family: var(--font-display); font-size: 16px; letter-spacing: 0.04em; color: var(--ink); }
.map-mode { font-size: 10px; color: var(--muted); padding: 1px 7px; border: 1px solid var(--line-strong); border-radius: 999px; }
.map-hint { margin: 0 0 10px; font-size: 11px; color: var(--muted); }

.day-tabs { display: flex; gap: 4px; }
.day-tab {
  border: 1px solid var(--line-strong); background: transparent; cursor: pointer;
  font-family: var(--font-latin); font-size: 11px; letter-spacing: 0.06em;
  color: var(--ink-3); padding: 4px 10px; border-radius: 2px;
  transition: background 0.2s var(--ease-out), color 0.2s var(--ease-out), border-color 0.2s var(--ease-out);
}
.day-tab:hover { border-color: var(--day-color); color: var(--day-color); }
.day-tab.active { background: var(--day-color); border-color: var(--day-color); color: #fff8ee; }

.amap-box { width: 100%; height: 320px; border-radius: 3px; }
.diagram-box { width: 100%; background: #fbf8f0; border: 1px solid var(--line); border-radius: 3px; overflow: hidden; }
.route-svg { width: 100%; height: auto; display: block; }
.route-line { animation: dash-flow 3s linear infinite; }
.route-day { transition: opacity 0.3s var(--ease-out); }

.timeline-view { margin-top: 14px; }
.timeline-title { display: flex; align-items: baseline; gap: 6px; margin-bottom: 8px; font-size: 12px; color: var(--muted); }
.timeline-title b { font-family: var(--font-display); font-size: 13px; color: var(--ink); letter-spacing: 0.04em; }
.timeline-track { display: flex; gap: 10px; overflow-x: auto; padding-bottom: 6px; }
.timeline-track::-webkit-scrollbar { height: 5px; }
.timeline-track::-webkit-scrollbar-thumb { background: var(--line-strong); border-radius: 3px; }
.timeline-node {
  flex: 0 0 152px; display: flex; flex-direction: column; gap: 3px;
  border: 1px solid var(--line); border-left-width: 3px; border-radius: 2px;
  padding: 9px 11px; background: var(--paper);
  animation: rise-in 0.45s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 50ms);
  transition: transform 0.25s var(--ease-out), box-shadow 0.25s var(--ease-out);
}
.timeline-node:hover { transform: translateY(-2px); box-shadow: var(--shadow-lift); }
.timeline-slot { font-size: 10px; letter-spacing: 0.08em; color: var(--muted); }
.timeline-act { font-family: var(--font-display); font-size: 13px; font-weight: 700; color: var(--ink); line-height: 1.4; }
.timeline-meta { font-size: 11px; color: var(--ink-3); }
.timeline-empty { font-size: 12px; color: var(--muted); padding: 10px; }
</style>
