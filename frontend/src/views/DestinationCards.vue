<script setup>
import { ref, computed } from 'vue'
import { cityArt, cityMeta, popularCities, allCities } from '../art/cityArt'

const props = defineProps({
  modelValue: { type: String, default: '' },
  cities: { type: Array, default: () => [] }
})
const emit = defineEmits(['update:modelValue', 'select'])

const expanded = ref(false)
const list = computed(() => expanded.value ? (props.cities.length ? props.cities : allCities) : popularCities)

function pick(city) {
  const next = props.modelValue === city ? '' : city
  emit('update:modelValue', next)
  emit('select', next)
}
</script>

<template>
  <div class="dest">
    <div class="dest-head">
      <div class="dest-title">
        <span class="dest-idx">01</span>
        <b>目的地</b>
        <small>DESTINATION</small>
      </div>
      <button class="dest-toggle" type="button" :aria-expanded="expanded" @click="expanded = !expanded">
        {{ expanded ? '收起' : '全部城市' }}
        <span class="dest-caret" :class="{ open: expanded }">↓</span>
      </button>
    </div>

    <div class="dest-grid" :class="{ expanded }">
      <button
        v-for="(city, i) in list"
        :key="city"
        type="button"
        class="dest-card"
        :class="{ active: modelValue === city }"
        :style="{ '--i': Math.min(i, 8) }"
        :aria-pressed="modelValue === city"
        @click="pick(city)"
      >
        <div class="dest-art" v-html="cityArt(city)"></div>
        <div class="dest-info">
          <b>{{ city }}</b>
          <span>{{ cityMeta(city).tag }}</span>
        </div>
        <span v-if="modelValue === city" class="dest-stamp">已选</span>
      </button>
    </div>
    <p class="dest-hint">点选即填入；拿不定主意就留空，让随行替你挑。</p>
  </div>
</template>

<style scoped>
.dest { margin-bottom: 18px; }

.dest-head { display: flex; align-items: baseline; justify-content: space-between; margin-bottom: 10px; }
.dest-title { display: flex; align-items: baseline; gap: 7px; }
.dest-idx { font-family: var(--font-latin); font-size: 10px; letter-spacing: 0.08em; color: var(--vermilion); }
.dest-title b { font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.04em; color: var(--ink); }
.dest-title small { font-family: var(--font-latin); font-size: 9px; letter-spacing: 0.16em; color: var(--muted); }
.dest-toggle {
  border: none; background: none; padding: 2px 0; cursor: pointer;
  font-size: 11px; color: var(--ink-3); letter-spacing: 0.04em;
  border-bottom: 1px solid transparent; transition: color 0.2s var(--ease-out), border-color 0.2s var(--ease-out);
}
.dest-toggle:hover { color: var(--vermilion); border-bottom-color: var(--vermilion); }
.dest-caret { display: inline-block; transition: transform 0.3s var(--ease-out); }
.dest-caret.open { transform: rotate(180deg); }

.dest-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 9px; }
.dest-grid.expanded { max-height: 324px; overflow-y: auto; padding-right: 4px; }
.dest-grid.expanded::-webkit-scrollbar { width: 5px; }
.dest-grid.expanded::-webkit-scrollbar-thumb { background: var(--line-strong); border-radius: 3px; }

.dest-card {
  position: relative; min-width: 0; padding: 0; overflow: hidden; text-align: left; cursor: pointer;
  background: var(--paper-2);
  border: 1px solid var(--line);
  border-radius: 3px;
  box-shadow: 0 1px 0 rgba(32, 37, 31, 0.04);
  transition: transform 0.35s var(--ease-out), box-shadow 0.35s var(--ease-out), border-color 0.25s var(--ease-out);
  animation: rise-in 0.5s var(--ease-out) both;
  animation-delay: calc(var(--i, 0) * 35ms);
}
.dest-card:hover { transform: translateY(-3px) rotate(-0.5deg); border-color: var(--line-strong); box-shadow: var(--shadow-lift); }
.dest-card.active { border-color: var(--ink); box-shadow: 0 0 0 1px var(--ink), var(--shadow-lift); }
.dest-art { width: 100%; aspect-ratio: 16 / 10; overflow: hidden; background: var(--paper-3); }
.dest-art :deep(svg) { width: 100%; height: 100%; display: block; transition: transform 0.7s var(--ease-out); }
.dest-card:hover .dest-art :deep(svg) { transform: scale(1.06); }
.dest-info { min-width: 0; padding: 6px 8px 8px; display: flex; flex-direction: column; gap: 1px; }
.dest-info b { font-family: var(--font-display); font-size: 13px; font-weight: 700; color: var(--ink); letter-spacing: 0.04em; }
.dest-info span { font-size: 10px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.dest-stamp {
  position: absolute; top: 5px; right: 5px;
  width: 32px; height: 32px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  border: 1.5px solid var(--vermilion); color: var(--vermilion);
  background: rgba(250, 246, 236, 0.88);
  font-family: var(--font-display); font-size: 10px; font-weight: 700; letter-spacing: 0.02em;
  transform: rotate(-8deg);
  animation: stamp-in 0.4s var(--ease-out) both;
}

.dest-hint { margin: 9px 0 0; font-size: 10.5px; color: var(--muted); letter-spacing: 0.02em; }

@media (max-width: 520px) {
  .dest-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
</style>
