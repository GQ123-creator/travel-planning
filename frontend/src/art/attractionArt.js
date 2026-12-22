/**
 * 景点手绘插画库 —— 纯 SVG，零网络、零额度、零依赖。
 * 景点名是动态生成的，按「名称关键词优先 + category 兜底」映射到手绘场景，
 * 为任意景点生成一张扁平可爱风的缩略插画。
 */

// 类别配色：[主体色, 点缀色, 天空顶, 天空底]
const PALETTE = {
  人文: ['#cf6a4a', '#f0b45c', '#fde6d2', '#fff5ea'],
  自然: ['#4f9b86', '#e6b45c', '#d6efe8', '#f1fbf6'],
  网红: ['#5a7fc0', '#f2b45e', '#dbe6fb', '#f5f8ff'],
  美食: ['#e07a4f', '#f3c05c', '#ffe6cf', '#fff6ea'],
  亲子: ['#d96f8a', '#8fc7e0', '#fde1ea', '#fff4f8'],
  徒步: ['#4f8a6a', '#a8cf7a', '#dcefd8', '#f4fbef'],
  default: ['#6a9c8c', '#e8bc60', '#dcece4', '#f6fbf7'],
}

// 关键词 → 场景（顺序即优先级，越具体越靠前）
const RULES = [
  [/(熊猫|动物园|海洋馆|水族馆|欢乐谷|乐园)/, 'panda'],
  [/(冰雪大世界|冰雕|冰灯|滑雪)/, 'snowWorld'],
  [/(夜景|夜游|灯光|珠江夜|两江夜)/, 'nightView'],
  [/(塔|小蛮腰|明珠|电视塔|纪念塔)/, 'tower'],
  [/(博物馆|博物院|美术馆|纪念馆|科技馆|档案馆)/, 'museum'],
  [/(雪山|玉龙|冰川|雪岭)/, 'snowMountain'],
  [/(寺|祠|庙|观|庵|故宫|宫殿|王府|孔庙|文庙)/, 'temple'],
  [/(古城|古镇|古街|老街|巷|里|坊|村|寨|土楼)/, 'ancientTown'],
  [/(草原|沙漠|戈壁|莫高|窟|鸣沙|月牙)/, 'desert'],
  [/(瀑布|峡谷|九寨|黄龙|溪流|潭)/, 'waterfall'],
  [/(湖|海|江|河|湾|湿地|岛|海滨|沙滩)/, 'lake'],
  [/(山|峰|岭|崖|嶂|林|徒步|古道)/, 'mountain'],
  [/(公园|植物园|花园|园林|苑|湿地公园|绿道)/, 'park'],
  [/(火锅|串串|小吃|美食|餐馆|菜|面|川|粉|馄饨|包|豆腐|鱼|排骨|烧|卤|糕点|茶|片儿)/, 'food'],
  [/(街|路|市集|广场|步行街|商圈|步行)/, 'foodStreet'],
]

function paletteOf(category) {
  return PALETTE[category] || PALETTE.default
}

export function classifyAttraction(title = '', category = '') {
  for (const [re, scene] of RULES) if (re.test(title)) return scene
  const byCat = {
    人文: 'temple', 自然: 'mountain', 网红: 'tower',
    美食: 'food', 亲子: 'panda', 徒步: 'mountain',
  }
  return byCat[category] || 'default'
}

let seq = 0
const uid = () => `aa${++seq}`

function base(p) {
  return `
    <circle cx="268" cy="36" r="17" fill="${p[1]}" opacity="0.8"/>
    <g fill="#fff" opacity="0.8"><ellipse cx="54" cy="38" rx="20" ry="7"/><circle cx="44" cy="34" r="8"/><circle cx="60" cy="31" r="10"/></g>`
}

function ground(p, y = 152) {
  return `<path d="M0 ${y} Q160 ${y - 10} 320 ${y} L320 180 L0 180 Z" fill="${p[0]}" opacity="0.5"/>`
}

const S = {
  temple(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <rect x="118" y="96" width="84" height="52" fill="#f2e3cf"/>
      <rect x="110" y="88" width="100" height="10" rx="2" fill="${c}"/>
      <path d="M100 90 L160 60 L220 90 Z" fill="${c}"/>
      <path d="M160 60 v-8" stroke="${a}" stroke-width="3"/>
      <rect x="152" y="112" width="16" height="36" rx="2" fill="${a}"/>
      <rect x="128" y="106" width="14" height="18" rx="2" fill="#fff" opacity="0.85"/>
      <rect x="178" y="106" width="14" height="18" rx="2" fill="#fff" opacity="0.85"/>`
  },
  museum(p) {
    const [c, a] = p
    let cols = ''
    for (let i = 0; i < 6; i++) cols += `<rect x="${86 + i * 26}" y="82" width="12" height="66" fill="#fff8ee"/>`
    return `${ground(p, 150)}
      <rect x="78" y="78" width="164" height="74" fill="#f2ece2"/>
      ${cols}
      <path d="M70 80 L160 44 L250 80 Z" fill="${c}"/>
      <path d="M160 44 v-10" stroke="${a}" stroke-width="3"/>
      <rect x="64" y="148" width="192" height="10" rx="2" fill="${c}" opacity="0.7"/>`
  },
  ancientTown(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <rect x="56" y="96" width="52" height="54" fill="#f4e6d2"/>
      <rect x="116" y="82" width="52" height="68" fill="#f9efe0"/>
      <rect x="176" y="92" width="52" height="58" fill="#f4e6d2"/>
      <path d="M50 96 L82 72 L114 96 Z" fill="${c}"/>
      <path d="M110 82 L142 58 L174 82 Z" fill="${c}" opacity="0.85"/>
      <path d="M170 92 L202 68 L234 92 Z" fill="${c}"/>
      <rect x="72" y="112" width="16" height="20" fill="${a}"/>
      <rect x="132" y="100" width="16" height="20" fill="${a}"/>
      <rect x="192" y="110" width="16" height="20" fill="${a}"/>`
  },
  tower(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <rect x="148" y="70" width="24" height="82" rx="4" fill="${c}"/>
      <path d="M160 30 L152 70 h16 Z" fill="${a}"/>
      <rect x="140" y="94" width="40" height="8" rx="3" fill="${a}"/>
      <rect x="136" y="118" width="48" height="9" rx="3" fill="${a}"/>
      <circle cx="160" cy="26" r="5" fill="${c}"/>
      <rect x="126" y="148" width="68" height="9" rx="3" fill="${c}" opacity="0.7"/>`
  },
  nightView(p) {
    const [c, a] = p
    return `
      <rect x="0" y="120" width="320" height="60" fill="${c}" opacity="0.4"/>
      <rect x="36" y="86" width="30" height="40" rx="2" fill="${c}" opacity="0.75"/>
      <rect x="72" y="66" width="34" height="60" rx="2" fill="${c}"/>
      <rect x="112" y="92" width="28" height="34" rx="2" fill="${c}" opacity="0.7"/>
      <rect x="196" y="76" width="32" height="50" rx="2" fill="${c}" opacity="0.8"/>
      <rect x="234" y="60" width="30" height="66" rx="2" fill="${c}"/>
      <g fill="${a}"><rect x="78" y="74" width="6" height="6"/><rect x="92" y="90" width="6" height="6"/><rect x="240" y="70" width="6" height="6"/><rect x="254" y="92" width="6" height="6"/></g>
      <path d="M132 132 h56 l-8 14 h-40 Z" fill="#fff"/>
      <path d="M160 132 v-22" stroke="#7a6a55" stroke-width="2"/>`
  },
  snowMountain(p) {
    const [c, a] = p
    return `${ground(p, 152)}
      <path d="M40 152 L112 46 L184 152 Z" fill="${c}" opacity="0.85"/>
      <path d="M112 46 L140 96 L124 88 L112 100 L100 88 L84 96 Z" fill="#fff"/>
      <path d="M148 152 L212 66 L276 152 Z" fill="${c}" opacity="0.65"/>
      <path d="M212 66 L236 110 L222 102 L212 114 L200 102 Z" fill="#fff"/>`
  },
  mountain(p) {
    const [c, a] = p
    return `${ground(p, 152)}
      <path d="M28 152 L98 50 L166 152 Z" fill="${c}" opacity="0.9"/>
      <path d="M98 50 L122 94 L108 86 L98 98 L86 86 Z" fill="#fff" opacity="0.85"/>
      <path d="M138 152 L202 66 L266 152 Z" fill="${c}" opacity="0.7"/>
      <path d="M0 156 Q160 140 320 156" fill="none" stroke="${a}" stroke-width="3" opacity="0.6"/>`
  },
  lake(p) {
    const [c, a] = p
    return `${ground(p, 138)}
      <rect x="0" y="138" width="320" height="42" fill="${c}" opacity="0.4"/>
      <g fill="none" stroke="#fff" stroke-width="2.4" opacity="0.85" stroke-linecap="round">
        <path d="M36 150 q14 -5 28 0"/><path d="M96 162 q14 -5 28 0"/><path d="M196 150 q14 -5 28 0"/><path d="M258 164 q14 -5 28 0"/>
      </g>
      <path d="M124 134 q20 -10 40 0 l-6 12 h-28 Z" fill="${a}"/>
      <path d="M144 134 v-20" stroke="#7a6a55" stroke-width="2"/>`
  },
  waterfall(p) {
    const [c, a] = p
    return `${ground(p, 152)}
      <path d="M92 76 L160 44 L228 76 L228 126 L92 126 Z" fill="${c}" opacity="0.75"/>
      <path d="M136 96 q24 -8 48 0 l-6 42 h-36 Z" fill="#fff" opacity="0.6"/>
      <path d="M144 100 v40 M158 98 v42 M172 98 v42 M184 100 v40" stroke="#fff" stroke-width="3" opacity="0.9"/>
      <ellipse cx="160" cy="142" rx="58" ry="13" fill="${a}" opacity="0.6"/>`
  },
  park(p) {
    const [c, a] = p
    return `${ground(p, 146)}
      <path d="M0 146 Q160 134 320 146" fill="none" stroke="#fff" stroke-width="4" opacity="0.6"/>
      <g stroke="#8a6a4a" stroke-width="5" stroke-linecap="round"><path d="M76 146 v-30"/><path d="M120 146 v-24"/></g>
      <circle cx="76" cy="102" r="24" fill="${c}" opacity="0.85"/><circle cx="62" cy="112" r="16" fill="${c}"/><circle cx="92" cy="112" r="16" fill="${c}"/>
      <circle cx="120" cy="108" r="19" fill="${a}" opacity="0.85"/>
      <g fill="${a}"><circle cx="208" cy="138" r="5"/><circle cx="226" cy="132" r="4"/><circle cx="248" cy="140" r="5"/></g>`
  },
  food(p) {
    const [c, a] = p
    return `${ground(p, 152)}
      <ellipse cx="160" cy="146" rx="74" ry="16" fill="${c}" opacity="0.35"/>
      <path d="M96 108 q64 -18 128 0 q-8 44 -64 44 q-56 0 -64 -44 Z" fill="#fff5e8"/>
      <ellipse cx="160" cy="108" rx="64" ry="16" fill="${c}"/>
      <ellipse cx="160" cy="106" rx="48" ry="10" fill="${a}"/>
      <g stroke="${a}" stroke-width="3" stroke-linecap="round" fill="none" opacity="0.8"><path d="M140 92 q-8 -12 0 -22"/><path d="M160 90 q-8 -12 0 -22"/><path d="M180 92 q-8 -12 0 -22"/></g>
      <path d="M244 104 l30 -22 M250 112 l32 -20" stroke="#9a7a55" stroke-width="4" stroke-linecap="round"/>`
  },
  foodStreet(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <rect x="60" y="88" width="60" height="60" fill="#f4e6d2"/><rect x="200" y="88" width="60" height="60" fill="#f4e6d2"/>
      <path d="M56 88 L90 66 L124 88 Z" fill="${c}"/><path d="M196 88 L230 66 L264 88 Z" fill="${c}"/>
      <rect x="72" y="96" width="36" height="16" fill="${a}"/><rect x="212" y="96" width="36" height="16" fill="${a}"/>
      <circle cx="152" cy="92" r="15" fill="${a}"/><path d="M146 92 h12 M152 86 v12" stroke="#fff" stroke-width="2.5"/>
      <path d="M138 150 q22 -10 44 0" fill="none" stroke="#fff" stroke-width="3" opacity="0.7"/>`
  },
  panda(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <g stroke="#5a9e6f" stroke-width="5" stroke-linecap="round"><path d="M46 150 v-40"/><path d="M70 150 v-34"/></g>
      <g fill="#5a9e6f"><ellipse cx="54" cy="96" rx="5" ry="13" transform="rotate(-30 54 96)"/><ellipse cx="66" cy="104" rx="5" ry="12" transform="rotate(28 66 104)"/></g>
      <circle cx="164" cy="112" r="36" fill="#fff"/>
      <circle cx="140" cy="88" r="11" fill="#3a3a3a"/><circle cx="188" cy="88" r="11" fill="#3a3a3a"/>
      <ellipse cx="151" cy="108" rx="7" ry="9" fill="#3a3a3a" transform="rotate(-16 151 108)"/>
      <ellipse cx="177" cy="108" rx="7" ry="9" fill="#3a3a3a" transform="rotate(16 177 108)"/>
      <circle cx="152" cy="107" r="2.5" fill="#fff"/><circle cx="178" cy="107" r="2.5" fill="#fff"/>
      <ellipse cx="164" cy="122" rx="5" ry="3.5" fill="#3a3a3a"/>`
  },
  snowWorld(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <path d="M78 148 L104 74 L130 148 Z" fill="#a8d6e8"/>
      <path d="M136 148 L168 60 L200 148 Z" fill="#8fc7e0"/>
      <path d="M204 148 L228 88 L252 148 Z" fill="#a8d6e8"/>
      <rect x="98" y="112" width="12" height="12" fill="#fff" opacity="0.8"/>
      <rect x="160" y="100" width="16" height="16" fill="#fff" opacity="0.8"/>
      <g fill="#fff" opacity="0.9"><circle cx="60" cy="56" r="3"/><circle cx="120" cy="40" r="3"/><circle cx="230" cy="46" r="3"/><circle cx="272" cy="64" r="3"/></g>`
  },
  desert(p) {
    const [c, a] = p
    return `${ground(p, 128)}
      <circle cx="250" cy="50" r="24" fill="${a}" opacity="0.9"/>
      <path d="M0 130 Q80 96 160 126 T320 120 L320 180 L0 180 Z" fill="${c}" opacity="0.5"/>
      <path d="M0 150 Q90 120 180 146 T320 142 L320 180 L0 180 Z" fill="${c}" opacity="0.7"/>
      <g fill="#8a6a4a"><ellipse cx="112" cy="132" rx="16" ry="8"/><circle cx="98" cy="124" r="7"/><path d="M104 138 v12 M120 138 v12" stroke="#8a6a4a" stroke-width="3"/></g>
      <ellipse cx="256" cy="152" rx="30" ry="8" fill="#7fc9c4" opacity="0.7"/>`
  },
  default(p) {
    const [c, a] = p
    return `${ground(p, 150)}
      <rect x="120" y="90" width="80" height="60" fill="#f2e8dc"/>
      <path d="M112 92 L160 62 L208 92 Z" fill="${c}"/>
      <rect x="152" y="108" width="16" height="42" rx="2" fill="${a}"/>
      <circle cx="160" cy="52" r="5" fill="${a}"/>`
  },
}

/** 生成景点插画 SVG；activity = { title, category } */
export function attractionArt(activity = {}) {
  const scene = classifyAttraction(activity.title || '', activity.category || '')
  const p = paletteOf(activity.category)
  const id = uid()
  const draw = (S[scene] || S.default)(p)
  return `<svg viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="${activity.title || '景点'}插画">
    <defs><linearGradient id="sky${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="${p[2]}"/><stop offset="100%" stop-color="${p[3]}"/>
    </linearGradient></defs>
    <rect width="320" height="180" fill="url(#sky${id})"/>
    ${base(p)}
    ${draw}
  </svg>`
}
