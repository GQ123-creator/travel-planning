/**
 * 城市手绘插画库 —— 纯 SVG，零网络、零额度、零依赖。
 * 每个城市映射到一个手绘场景 + 主题配色，生成可爱扁平风的风景插画。
 * 用于目的地卡片、方案封面、历史记录缩略图。
 */

// 主题配色：sky = [天空顶色, 天空底色]；c = 主体色；accent = 点缀色
const META = {
  北京:   { emoji: '🏯', tag: '皇城根儿 · 故宫长城',       scene: 'palace',    c: '#d9603b', accent: '#f4b942', sky: ['#ffe0c7', '#fff4e8'] },
  西安:   { emoji: '🏛️', tag: '千年古都 · 兵马俑',         scene: 'palace',    c: '#c05a3e', accent: '#e8a94b', sky: ['#fde3cf', '#fff5ea'] },
  南京:   { emoji: '🏯', tag: '六朝金粉 · 秦淮河',         scene: 'ancient',   c: '#b6513f', accent: '#e2a24a', sky: ['#fbe1d0', '#fff5ec'] },
  洛阳:   { emoji: '🌸', tag: '牡丹花城 · 龙门石窟',       scene: 'ancient',   c: '#cf6b83', accent: '#f0b8c6', sky: ['#ffe1ea', '#fff4f7'] },
  天津:   { emoji: '🎡', tag: '海河之畔 · 哏都',           scene: 'ancient',   c: '#5b82a8', accent: '#e8b45c', sky: ['#dcecfb', '#f3f8ff'] },
  长沙:   { emoji: '🌶️', tag: '烟火人间 · 橘子洲',         scene: 'ancient',   c: '#d15b45', accent: '#f2b44e', sky: ['#ffe3cf', '#fff5e9'] },

  上海:   { emoji: '🌆', tag: '魔都 · 外滩夜色',           scene: 'skyline',   c: '#4a72a8', accent: '#f2c15a', sky: ['#cfe3fa', '#f2f7ff'] },
  深圳:   { emoji: '🏙️', tag: '创新之城 · 科技感',         scene: 'skyline',   c: '#3f7f9c', accent: '#6fd0c4', sky: ['#cfeef3', '#f2fbff'] },
  广州:   { emoji: '🌇', tag: '花城 · 小蛮腰',             scene: 'skyline',   c: '#c2607a', accent: '#f3b45f', sky: ['#fbd9e3', '#fff3f7'] },
  武汉:   { emoji: '🌉', tag: '江城 · 黄鹤楼',             scene: 'bridge',    c: '#b5673f', accent: '#e9b25a', sky: ['#fbe2cf', '#fff5ea'] },
  重庆:   { emoji: '🌃', tag: '8D魔幻 · 洪崖洞',           scene: 'bridge',    c: '#9c5470', accent: '#f0a860', sky: ['#f7dbe8', '#fff2f7'] },

  成都:   { emoji: '🐼', tag: '巴适得板 · 熊猫老家',       scene: 'panda',     c: '#5a9e6f', accent: '#e8c15a', sky: ['#dff0dc', '#f4fbef'] },
  杭州:   { emoji: '🍃', tag: '诗画江南 · 西湖',           scene: 'lake',      c: '#5c9d8c', accent: '#e6b45c', sky: ['#d8efea', '#f2fbf7'] },
  苏州:   { emoji: '🏞️', tag: '园林甲天下',               scene: 'garden',    c: '#6d9c6a', accent: '#e0b45c', sky: ['#e2f0dc', '#f6fbef'] },
  扬州:   { emoji: '🌿', tag: '烟花三月 · 瘦西湖',         scene: 'garden',    c: '#7aa36b', accent: '#ecc164', sky: ['#e6f1dc', '#f8fbef'] },
  大理:   { emoji: '⛰️', tag: '风花雪月 · 洱海',           scene: 'lake',      c: '#5e94a8', accent: '#eec06a', sky: ['#d9eefa', '#f4faff'] },
  昆明:   { emoji: '🌺', tag: '春城 · 四季如春',           scene: 'lake',      c: '#5da17a', accent: '#ef9db0', sky: ['#e0f3e4', '#f7fcf0'] },

  桂林:   { emoji: '⛰️', tag: '山水甲天下',               scene: 'mountain',  c: '#4f9b86', accent: '#e6b45c', sky: ['#d6efe8', '#f1fbf6'] },
  黄山:   { emoji: '☁️', tag: '云海奇松 · 迎客松',         scene: 'mountain',  c: '#5b86a8', accent: '#e8c06a', sky: ['#d8e9f8', '#f4faff'] },
  张家界: { emoji: '🏔️', tag: '峰林仙境 · 阿凡达',        scene: 'mountain',  c: '#5a8f9c', accent: '#ecd06a', sky: ['#d8eff2', '#f4fcff'] },
  九寨沟: { emoji: '💧', tag: '童话世界 · 水景',           scene: 'waterfall', c: '#4a9fa0', accent: '#8fd6c4', sky: ['#d4eef0', '#f2fbfb'] },
  贵阳:   { emoji: '🌳', tag: '爽爽的 · 林城',             scene: 'waterfall', c: '#559b78', accent: '#9cd0a0', sky: ['#dcefe0', '#f4fbf3'] },

  三亚:   { emoji: '🏖️', tag: '椰风海韵 · 天涯海角',       scene: 'coast',     c: '#3fa2b0', accent: '#f2c25e', sky: ['#cbeef4', '#f6fcff'] },
  厦门:   { emoji: '🌊', tag: '海上花园 · 鼓浪屿',         scene: 'coast',     c: '#4a97a8', accent: '#eeb45e', sky: ['#d2edf4', '#f4fbff'] },
  青岛:   { emoji: '🍺', tag: '红瓦绿树 · 啤酒城',         scene: 'coast',     c: '#4c86a4', accent: '#e07a5f', sky: ['#d5e9f7', '#f4faff'] },
  泉州:   { emoji: '⛵', tag: '海丝起点 · 刺桐城',         scene: 'coast',     c: '#4f9a9c', accent: '#efb661', sky: ['#d6eef0', '#f6fcff'] },

  丽江:   { emoji: '🏔️', tag: '雪山古城 · 慢生活',         scene: 'snow',      c: '#6d8fae', accent: '#d9746a', sky: ['#deeafa', '#f6faff'] },
  哈尔滨: { emoji: '❄️', tag: '冰城 · 冰雪童话',           scene: 'snow',      c: '#6f93b5', accent: '#a8d6e8', sky: ['#dcecfb', '#f6fbff'] },
  拉萨:   { emoji: '🏔️', tag: '日光之城 · 布达拉宫',       scene: 'snow',      c: '#c07a52', accent: '#e9c46a', sky: ['#d3e6f7', '#f5faff'] },
  敦煌:   { emoji: '🐫', tag: '大漠孤烟 · 莫高窟',         scene: 'desert',    c: '#cf8b4a', accent: '#f0c46a', sky: ['#fbe2b8', '#fff4df'] },
}

const DEFAULT = { emoji: '🧭', tag: '说走就走 · 去看看', scene: 'mountain', c: '#6a9c8c', accent: '#e8bc60', sky: ['#dcece4', '#f6fbf7'] }

export function cityMeta(city) {
  return META[city] || DEFAULT
}

export const popularCities = ['北京', '上海', '成都', '杭州', '西安', '桂林', '三亚', '丽江', '重庆', '厦门']
export const allCities = Object.keys(META)

let seq = 0
const uid = () => `ca${++seq}`

// —— 公共装饰 ——
function deco(id, meta) {
  return `
    <circle cx="264" cy="38" r="20" fill="${meta.accent}" opacity="0.85"/>
    <g fill="#fff" opacity="0.82">
      <ellipse cx="58" cy="40" rx="24" ry="9"/>
      <circle cx="46" cy="36" r="10"/><circle cx="62" cy="32" r="13"/>
      <ellipse cx="196" cy="62" rx="18" ry="7"/>
      <circle cx="188" cy="58" r="8"/><circle cx="200" cy="56" r="10"/>
    </g>
    <g fill="none" stroke="#fff" stroke-width="2.4" stroke-linecap="round" opacity="0.9">
      <path d="M96 46 q6 -6 12 0 q6 -6 12 0"/>
      <path d="M124 60 q5 -5 10 0 q5 -5 10 0"/>
    </g>`
}

function hills(meta, layers = 2) {
  const c = meta.c
  const l1 = `<path d="M0 118 Q48 74 104 112 T214 104 T320 112 L320 180 L0 180 Z" fill="${c}" opacity="0.28"/>`
  const l2 = `<path d="M0 138 Q70 96 138 132 T256 126 T320 134 L320 180 L0 180 Z" fill="${c}" opacity="0.42"/>`
  return layers === 2 ? l1 + l2 : l2
}

function ground(meta, y = 150) {
  return `<path d="M0 ${y} Q160 ${y - 12} 320 ${y} L320 180 L0 180 Z" fill="${meta.c}" opacity="0.55"/>`
}

function windows(x, y, w, h, color = '#fff', op = 0.75) {
  let s = ''
  for (let r = 0; r < 3; r++) for (let col = 0; col < 2; col++) {
    s += `<rect x="${x + col * (w / 2 + 3)}" y="${y + r * (h / 3 + 3)}" width="${w / 2 - 4}" height="${h / 3 - 3}" rx="1.5" fill="${color}" opacity="${op}"/>`
  }
  return s
}

// —— 场景绘制 ——
const S = {
  palace(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <rect x="112" y="96" width="96" height="54" fill="#f0e2cf"/>
      <rect x="104" y="88" width="112" height="12" rx="2" fill="${c}"/>
      <path d="M96 88 L160 58 L224 88 Z" fill="${c}"/>
      <path d="M160 58 L160 52 M104 88 L98 82 M216 88 L222 82" stroke="${a}" stroke-width="3"/>
      <rect x="150" y="112" width="20" height="38" rx="2" fill="${a}"/>
      <rect x="124" y="106" width="16" height="20" rx="2" fill="#fff" opacity="0.85"/>
      <rect x="180" y="106" width="16" height="20" rx="2" fill="#fff" opacity="0.85"/>
      <rect x="100" y="150" width="120" height="12" rx="3" fill="${c}" opacity="0.7"/>
      ${ground(meta, 158)}`
  },
  skyline(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <rect x="40" y="94" width="34" height="58" rx="3" fill="#f3ece2"/>
      <rect x="80" y="66" width="40" height="86" rx="3" fill="#fffaf2"/>
      <rect x="126" y="44" width="36" height="108" rx="3" fill="${c}"/>
      <rect x="170" y="78" width="38" height="74" rx="3" fill="#fffaf2"/>
      <rect x="214" y="60" width="34" height="92" rx="3" fill="${c}" opacity="0.8"/>
      ${windows(46, 102, 22, 44)}${windows(86, 74, 28, 70)}${windows(176, 86, 26, 60)}
      <path d="M144 44 L144 22 M144 30 L134 22 M144 30 L154 22" stroke="${a}" stroke-width="3" stroke-linecap="round"/>
      <circle cx="144" cy="20" r="4" fill="${a}"/>
      ${ground(meta, 152)}`
  },
  panda(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 2)}
      <g stroke="${c}" stroke-width="5" stroke-linecap="round">
        <path d="M40 160 Q46 110 40 66"/><path d="M64 160 Q70 112 64 74"/>
        <path d="M270 160 Q264 108 270 62"/><path d="M294 160 Q288 116 294 78"/>
      </g>
      <g fill="${c}" opacity="0.85">
        <ellipse cx="52" cy="82" rx="5" ry="14" transform="rotate(-30 52 82)"/>
        <ellipse cx="72" cy="92" rx="5" ry="13" transform="rotate(28 72 92)"/>
        <ellipse cx="258" cy="78" rx="5" ry="14" transform="rotate(26 258 78)"/>
        <ellipse cx="282" cy="94" rx="5" ry="13" transform="rotate(-28 282 94)"/>
      </g>
      <circle cx="160" cy="110" r="40" fill="#fff"/>
      <circle cx="130" cy="82" r="13" fill="#3a3a3a"/><circle cx="190" cy="82" r="13" fill="#3a3a3a"/>
      <ellipse cx="145" cy="106" rx="8" ry="10" fill="#3a3a3a" transform="rotate(-18 145 106)"/>
      <ellipse cx="175" cy="106" rx="8" ry="10" fill="#3a3a3a" transform="rotate(18 175 106)"/>
      <circle cx="146" cy="105" r="3" fill="#fff"/><circle cx="176" cy="105" r="3" fill="#fff"/>
      <ellipse cx="160" cy="122" rx="6" ry="4" fill="#3a3a3a"/>
      <path d="M160 126 q-8 10 -16 2 M160 126 q8 10 16 2" fill="none" stroke="#3a3a3a" stroke-width="2" stroke-linecap="round"/>
      <ellipse cx="160" cy="116" rx="30" ry="34" fill="${a}" opacity="0"/>
      ${ground(meta, 152)}`
  },
  lake(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 2)}
      <rect x="222" y="72" width="26" height="66" fill="#f7efe2"/>
      <path d="M218 74 L235 50 L252 74 Z" fill="${c}"/>
      <path d="M222 90 h26 M222 106 h26 M222 122 h26" stroke="${a}" stroke-width="2.5"/>
      <rect x="232" y="34" width="6" height="16" fill="${a}"/>
      <rect x="0" y="138" width="320" height="42" fill="${c}" opacity="0.35"/>
      <g fill="none" stroke="#fff" stroke-width="2" opacity="0.75">
        <path d="M40 150 q16 -5 32 0"/><path d="M96 162 q16 -5 32 0"/><path d="M172 152 q16 -5 32 0"/>
      </g>
      <path d="M120 146 q18 -10 36 0 l-6 10 h-24 Z" fill="${a}"/>
      <path d="M138 146 v-22" stroke="#7a6a55" stroke-width="2"/>`
  },
  mountain(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <path d="M36 150 L104 44 L168 150 Z" fill="${c}" opacity="0.9"/>
      <path d="M104 44 L134 92 L118 84 L104 96 L92 82 L78 92 Z" fill="#fff" opacity="0.9"/>
      <path d="M140 150 L204 60 L268 150 Z" fill="${c}" opacity="0.72"/>
      <path d="M204 60 L230 104 L214 96 L202 108 L190 96 Z" fill="#fff" opacity="0.8"/>
      <rect x="180" y="132" width="4" height="18" fill="#6b5a48"/>
      <path d="M182 132 q-16 4 -22 -6 M182 136 q16 4 22 -6 M182 128 q-12 -2 -16 -10 M182 128 q12 -2 16 -10"
        stroke="#4f8a6a" stroke-width="4" stroke-linecap="round" fill="none"/>
      ${ground(meta, 156)}`
  },
  snow(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <path d="M20 150 L96 50 L172 150 Z" fill="#eef4fb"/>
      <path d="M96 50 L124 96 L108 88 L96 100 L84 88 L68 96 Z" fill="#fff"/>
      <path d="M156 150 L226 66 L300 150 Z" fill="${c}" opacity="0.55"/>
      <path d="M226 66 L250 108 L236 100 L226 112 L214 100 Z" fill="#fff"/>
      <rect x="120" y="116" width="52" height="34" fill="${a}"/>
      <path d="M114 118 L146 98 L178 118 Z" fill="${c}"/>
      <rect x="138" y="128" width="14" height="22" rx="2" fill="#fff" opacity="0.9"/>
      <g stroke="#4a7a5c" stroke-width="3" stroke-linecap="round">
        <path d="M276 150 v-30"/><path d="M268 128 l8 -14 l8 14"/><path d="M264 138 l12 -20 l12 20"/>
      </g>
      ${ground(meta, 152)}`
  },
  coast(meta) {
    const c = meta.c, a = meta.accent
    return `
      <rect x="0" y="118" width="320" height="62" fill="${c}" opacity="0.55"/>
      <g fill="none" stroke="#fff" stroke-width="2.4" opacity="0.85" stroke-linecap="round">
        <path d="M20 132 q14 -5 28 0"/><path d="M70 146 q14 -5 28 0"/><path d="M200 134 q14 -5 28 0"/><path d="M262 150 q14 -5 28 0"/>
      </g>
      <rect x="0" y="158" width="320" height="22" fill="${a}" opacity="0.55"/>
      <path d="M244 156 Q236 108 246 70" stroke="#8a6a4a" stroke-width="6" fill="none" stroke-linecap="round"/>
      <g fill="${c}">
        <path d="M246 70 q-30 -18 -46 6 q26 -2 46 8 Z"/>
        <path d="M246 70 q30 -18 46 6 q-26 -2 -46 8 Z"/>
        <path d="M246 70 q-16 -26 -34 -24 q20 10 34 30 Z"/>
        <path d="M246 70 q16 -26 34 -24 q-20 10 -34 30 Z"/>
      </g>
      <path d="M84 118 l30 -8 l30 8 l-8 14 h-44 Z" fill="#fff"/>
      <path d="M114 110 v-26" stroke="#7a6a55" stroke-width="2.5"/>
      <path d="M114 86 l24 20 l-24 4 Z" fill="${a}"/>`
  },
  garden(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 2)}
      <rect x="128" y="94" width="64" height="56" fill="#f7efe1"/>
      <path d="M116 96 L160 64 L204 96 Z" fill="${c}"/>
      <path d="M160 64 v-10" stroke="${a}" stroke-width="3"/>
      <rect x="136" y="126" width="16" height="24" fill="${c}" opacity="0.8"/>
      <rect x="168" y="126" width="16" height="24" fill="${c}" opacity="0.8"/>
      <path d="M60 148 q40 -34 80 0" fill="none" stroke="${a}" stroke-width="6" stroke-linecap="round"/>
      <rect x="0" y="150" width="320" height="30" fill="${c}" opacity="0.35"/>
      <g fill="none" stroke="#fff" stroke-width="2" opacity="0.8"><path d="M36 158 q14 -4 28 0"/><path d="M220 164 q14 -4 28 0"/></g>
      <path d="M262 96 q-8 40 4 60" stroke="#7a9a5c" stroke-width="3" fill="none"/>
      <g fill="${c}" opacity="0.7"><ellipse cx="262" cy="110" rx="4" ry="11" transform="rotate(-30 262 110)"/><ellipse cx="268" cy="128" rx="4" ry="11" transform="rotate(24 268 128)"/></g>`
  },
  ancient(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <rect x="88" y="92" width="144" height="58" fill="#f1e4d2"/>
      <g stroke="${c}" stroke-width="3" opacity="0.5"><path d="M88 108 h144 M88 126 h144 M120 92 v58 M160 92 v58 M200 92 v58"/></g>
      <rect x="104" y="66" width="112" height="28" fill="#fff6ea"/>
      <path d="M92 68 L160 40 L228 68 Z" fill="${c}"/>
      <path d="M160 40 v-10" stroke="${a}" stroke-width="3"/>
      <rect x="148" y="74" width="24" height="20" rx="2" fill="${a}"/>
      <g fill="${a}"><circle cx="120" cy="80" r="5"/><circle cx="200" cy="80" r="5"/></g>
      <rect x="76" y="150" width="168" height="12" rx="3" fill="${c}" opacity="0.7"/>
      ${ground(meta, 160)}`
  },
  bridge(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 1)}
      <rect x="24" y="86" width="34" height="56" rx="2" fill="#fff5ea"/>
      <rect x="62" y="70" width="30" height="72" rx="2" fill="${c}" opacity="0.85"/>
      <rect x="250" y="78" width="32" height="64" rx="2" fill="#fff5ea"/>
      ${windows(28, 94, 26, 42, c, 0.6)}${windows(254, 86, 24, 48, c, 0.6)}
      <rect x="0" y="132" width="320" height="48" fill="${c}" opacity="0.3"/>
      <path d="M0 122 q160 40 320 0" fill="none" stroke="${a}" stroke-width="7" stroke-linecap="round"/>
      <path d="M0 112 q160 40 320 0" fill="none" stroke="#fff" stroke-width="3" opacity="0.8"/>
      <g fill="none" stroke="#fff" stroke-width="2" opacity="0.7"><path d="M40 148 q14 -4 28 0"/><path d="M180 156 q14 -4 28 0"/></g>`
  },
  waterfall(meta) {
    const c = meta.c, a = meta.accent
    return `${hills(meta, 2)}
      <path d="M96 76 L160 44 L224 76 L224 122 L96 122 Z" fill="${c}" opacity="0.75"/>
      <path d="M132 96 q28 -10 56 0 l-6 40 h-44 Z" fill="#fff" opacity="0.55"/>
      <path d="M140 100 v40 M152 98 v42 M164 98 v42 M176 100 v40" stroke="#fff" stroke-width="3" opacity="0.85"/>
      <ellipse cx="160" cy="142" rx="60" ry="14" fill="${a}" opacity="0.6"/>
      <g fill="none" stroke="#fff" stroke-width="2" opacity="0.85"><path d="M108 144 q12 -5 24 0"/><path d="M188 148 q12 -5 24 0"/></g>
      ${ground(meta, 156)}`
  },
  desert(meta) {
    const c = meta.c, a = meta.accent
    return `
      <circle cx="240" cy="52" r="26" fill="${a}" opacity="0.9"/>
      <path d="M0 128 Q80 84 160 122 T320 116 L320 180 L0 180 Z" fill="${c}" opacity="0.4"/>
      <path d="M0 146 Q90 112 180 142 T320 138 L320 180 L0 180 Z" fill="${c}" opacity="0.62"/>
      <g fill="#7a5a3a">
        <ellipse cx="112" cy="126" rx="16" ry="9"/>
        <circle cx="98" cy="116" r="7"/><circle cx="126" cy="116" r="7"/>
        <path d="M98 116 l-4 -12 M126 116 l4 -12" stroke="#7a5a3a" stroke-width="3" stroke-linecap="round"/>
        <path d="M104 132 v12 M120 132 v12" stroke="#7a5a3a" stroke-width="3" stroke-linecap="round"/>
      </g>
      <path d="M0 128 L320 128" stroke="#fff" stroke-width="0" />
      <ellipse cx="252" cy="150" rx="34" ry="9" fill="#7fc9c4" opacity="0.7"/>`
  },
}

/**
 * 生成城市插画 SVG 字符串。
 * @param {string} city 城市名
 * @returns {string} 完整的 <svg>...</svg>
 */
export function cityArt(city) {
  const meta = META[city] || DEFAULT
  const id = uid()
  const draw = (S[meta.scene] || S.mountain)(meta)
  return `<svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${city}风景插画">
    <defs><linearGradient id="sky${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="${meta.sky[0]}"/><stop offset="100%" stop-color="${meta.sky[1]}"/>
    </linearGradient></defs>
    <rect width="320" height="180" fill="url(#sky${id})"/>
    ${deco(id, meta)}
    ${draw}
  </svg>`
}
