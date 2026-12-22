<script setup>
import { ElMessage } from 'element-plus'
import { attractionArt } from '../art/attractionArt'

const props = defineProps({
  city: { type: String, default: '' },
  attractions: { type: Array, default: () => [] },
  loading: { type: Boolean, default: false },
  days: { type: Number, default: 1 },
  max: { type: Number, default: 3 },
  modelValue: { type: Array, default: () => [] }
})
const emit = defineEmits(['update:modelValue'])

const MAX_PER_DAY = 3

function isSelected(name) {
  return props.modelValue.includes(name)
}

function toggle(attr) {
  const selected = props.modelValue
  if (isSelected(attr.name)) {
    emit('update:modelValue', selected.filter((name) => name !== attr.name))
    return
  }
  if (selected.length >= props.max) {
    ElMessage.warning(`每天最多选 ${MAX_PER_DAY} 个景点，${props.days} 天最多选 ${props.max} 个`)
    return
  }
  emit('update:modelValue', [...selected, attr.name])
}
</script>

<template>
  <div class="picker">
    <div class="picker-head">
      <div class="picker-title">
        <span class="picker-idx">02</span>
        <b>想去的景点</b>
        <small>PICK YOUR SPOTS</small>
      </div>
      <span class="picker-count" :class="{ full: modelValue.length >= max }">
        <b>{{ modelValue.length }}</b> / {{ max }}
      </span>
    </div>
    <p class="picker-hint">每天最多 {{ MAX_PER_DAY }} 个 · {{ days }} 天最多 {{ max }} 个，顺序、时段和交通交给随行编排。</p>

    <div v-if="!city" class="picker-empty">
      <span class="picker-empty-mark">✦</span>
      先在上方选一座城市，再来挑想去的景点
    </div>
    <div v-else-if="loading" class="picker-empty">
      <span class="picker-loader" aria-hidden="true"></span>
      正在翻找 {{ city }} 的景点…
    </div>
    <div v-else-if="!attractions.length" class="picker-empty">
      暂未收录 {{ city }} 的景点，换个城市试试
    </div>
    <div v-else class="attr-grid">
      <button
        v-for="(a, i) in attractions"
        :key="a.name"
        type="button"
        class="attr-card"
        :class="{ active: isSelected(a.name), disabled: !isSelected(a.name) && modelValue.length >= max }"
        :style="{ '--i': Math.min(i, 8) }"
        :aria-pressed="isSelected(a.name)"
        @click="toggle(a)"
      >
        <div class="attr-art" v-html="attractionArt({ title: a.name, category: a.category })"></div>
        <div class="attr-info">
          <b class="attr-name">{{ a.name }}</b>
          <span class="attr-meta">{{ a.category }} · {{ a.duration }}h · {{ a.ticket > 0 ? `¥${a.ticket}` : '免费' }}</span>
        </div>
        <span class="attr-mark" :class="{ on: isSelected(a.name) }">{{ isSelected(a.name) ? '✓' : '+' }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.picker {
  margin-bottom: 18px; padding: 12px;
  background: var(--paper-2);
  border: 1px dashed var(--line-strong);
  border-radius: 4px;
}
.picker-head { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 4px; }
.picker-title { display: flex; align-items: baseline; gap: 7px; }
.picker-idx { font-family: var(--font-latin); font-size: 10px; letter-spacing: 0.08em; color: var(--vermilion); }
.picker-title b { font-family: var(--font-display); font-size: 15px; letter-spacing: 0.04em; color: var(--ink); }
.picker-title small { font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.16em; color: var(--muted); }
.picker-count {
  font-family: var(--font-latin); font-size: 11px; color: var(--ink-3);
  padding: 1px 8px; border: 1px solid var(--line-strong); border-radius: 999px;
  transition: color 0.2s var(--ease-out), border-color 0.2s var(--ease-out), background 0.2s var(--ease-out);
}
.picker-count b { font-size: 13px; color: var(--ink); }
.picker-count.full { color: var(--vermilion); border-color: var(--vermilion); background: #f8e7df; }
.picker-count.full b { color: var(--vermilion); }
.picker-hint { margin: 0 0 10px; font-size: 10.5px; line-height: 1.6; color: var(--muted); }

.picker-empty {
  display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 8px;
  padding: 22px 10px; text-align: center; font-size: 12px; color: var(--muted);
  background: var(--paper); border-radius: 3px;
}
.picker-empty-mark { font-size: 16px; color: var(--ochre); }
.picker-loader {
  width: 18px; height: 18px; border-radius: 50%;
  border: 1.5px solid var(--line-strong); border-top-color: var(--vermilion);
  animation: spin-slow 0.8s linear infinite;
}

.attr-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; max-height: 330px; overflow-y: auto; padding-right: 3px; }
.attr-grid::-webkit-scrollbar { width: 5px; }
.attr-grid::-webkit-scrollbar-thumb { background: var(--line-strong); border-radius: 3px; }

.attr-card {
  position: relative; min-width: 0; border: 1px solid var(--line); border-radius: 3px; padding: 0; overflow: hidden;
  cursor: pointer; background: var(--paper-2); text-align: left;
  transition: transform 0.3s var(--ease-out), box-shadow 0.3s var(--ease-out), border-color 0.2s var(--ease-out), opacity 0.2s;
  animation: rise-in 0.45s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 30ms);
}
.attr-card:hover { transform: translateY(-2px); border-color: var(--line-strong); box-shadow: var(--shadow-lift); }
.attr-card.active { border-color: var(--ink); box-shadow: 0 0 0 1px var(--ink); }
.attr-card.disabled { opacity: 0.45; cursor: not-allowed; }
.attr-card.disabled:hover { transform: none; box-shadow: none; border-color: var(--line); }
.attr-art { width: 100%; aspect-ratio: 16 / 9; overflow: hidden; background: var(--paper-3); }
.attr-art :deep(svg) { width: 100%; height: 100%; display: block; transition: transform 0.6s var(--ease-out); }
.attr-card:hover .attr-art :deep(svg) { transform: scale(1.05); }
.attr-info { min-width: 0; padding: 6px 8px 7px; display: flex; flex-direction: column; gap: 2px; }
.attr-name { font-family: var(--font-display); font-size: 12.5px; font-weight: 700; color: var(--ink); line-height: 1.35; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.attr-meta { font-size: 10px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.attr-mark {
  position: absolute; top: 5px; right: 5px;
  width: 20px; height: 20px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 12px; line-height: 1; font-weight: 700;
  color: var(--ink-3); background: rgba(250, 246, 236, 0.9);
  border: 1px solid var(--line-strong);
  transition: transform 0.25s var(--ease-out), background 0.2s var(--ease-out), color 0.2s var(--ease-out), border-color 0.2s var(--ease-out);
}
.attr-mark.on {
  color: #fff8ee; background: var(--vermilion); border-color: var(--vermilion);
  transform: rotate(-8deg) scale(1.05);
  box-shadow: 0 2px 6px rgba(201, 74, 46, 0.35);
}
</style>
