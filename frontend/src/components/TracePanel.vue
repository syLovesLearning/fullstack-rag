<script setup lang="ts">
import { computed, ref } from 'vue'
import type { TraceStep } from '../api/ragClient'

const props = defineProps<{
  traces: TraceStep[]
  totalElapsedMs?: number
  rewrittenQuery?: string | null
  refused?: boolean
  mcpFallback?: boolean
}>()

const expanded = ref<Record<string, boolean>>({})
const copied = ref(false)

const sumMs = computed(() => Math.max(1, props.totalElapsedMs || props.traces.reduce((a, t) => a + (t.elapsed_ms || 0), 0)))
const rerankDegraded = computed(() => props.traces.some((t) => t.step === '4.5_rerank' && t.detail?.degraded === true))

function widthPct(ms: number): string {
  return `${Math.min(100, Math.max(4, Math.round((ms / sumMs.value) * 100)))}%`
}

function summarizeStep(t: TraceStep): string[] {
  const d = t.detail || {}
  const pills: string[] = []
  if (typeof d.hit_count === 'number') pills.push(`命中 ${d.hit_count}`)
  if (typeof d.final_count === 'number') pills.push(`输出 ${d.final_count}`)
  if (typeof d.linked_cases === 'number') pills.push(`关联案例 ${d.linked_cases}`)
  if (typeof d.max_relevance === 'number') pills.push(`最高分 ${d.max_relevance}`)
  if (typeof d.context_chunks === 'number') pills.push(`上下文 ${d.context_chunks} 块`)
  if (typeof d.answer_chars === 'number') pills.push(`回答 ${d.answer_chars} 字`)
  if (d.provider) pills.push(String(d.provider))
  if (d.degraded === true) pills.push('降级')
  return pills
}

function toggleJson(step: string) { expanded.value[step] = !expanded.value[step] }

async function copyAll() {
  try {
    await navigator.clipboard.writeText(JSON.stringify(props.traces, null, 2))
    copied.value = true
    window.setTimeout(() => { copied.value = false }, 1500)
  } catch { /* ignore */ }
}
</script>

<template>
  <section v-if="traces.length" class="trace-box">
    <div class="trace-header">
      <div class="h-left">
        <strong>全链路执行 Trace</strong>
        <span class="pill-info">{{ traces.length }} 阶段 · 总耗时 {{ sumMs }} ms</span>
        <span v-if="rewrittenQuery" class="pill-ok" :title="rewrittenQuery">已改写: {{ rewrittenQuery.slice(0, 26) }}</span>
        <span v-if="refused" class="pill-err">触发低分拒答</span>
        <span v-if="mcpFallback" class="pill-warn">触发 MCP 补查</span>
        <span v-if="rerankDegraded" class="pill-warn">Rerank 本地降级</span>
      </div>
      <button class="copy-btn" @click="copyAll">{{ copied ? '已复制 JSON' : '复制完整 Trace' }}</button>
    </div>
    <div class="trace-list">
      <div v-for="t in traces" :key="t.step" class="trace-item">
        <div class="trace-top">
          <span class="step-tag">{{ t.title }}</span>
          <span class="ms-tag">{{ t.elapsed_ms }} ms</span>
        </div>
        <div class="bar-bg"><div class="bar-fill" :style="{ width: widthPct(t.elapsed_ms) }" /></div>
        <div class="meta-row">
          <span v-for="(p, idx) in summarizeStep(t)" :key="idx" class="k-pill">{{ p }}</span>
          <button class="json-btn" @click="toggleJson(t.step)">{{ expanded[t.step] ? '收起 JSON' : '原始 JSON' }}</button>
        </div>
        <pre v-if="expanded[t.step]" class="trace-json">{{ JSON.stringify(t.detail, null, 2) }}</pre>
      </div>
    </div>
  </section>
</template>

<style scoped>
.trace-box { background: #0f172a; color: #e2e8f0; border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
.trace-header, .h-left, .trace-top, .meta-row { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.h-left, .meta-row { justify-content: flex-start; }
.pill-info, .pill-ok, .pill-warn, .pill-err, .k-pill, .ms-tag { font-size: 11px; padding: 2px 7px; border-radius: 999px; }
.pill-info { background: #1e293b; color: #94a3b8; } .pill-ok { background: #064e3b; color: #6ee7b7; }
.pill-warn { background: #78350f; color: #fcd34d; } .pill-err { background: #7f1d1d; color: #fca5a5; }
.copy-btn, .json-btn { border: 1px solid #334155; background: #1e293b; color: #cbd5e1; border-radius: 6px; font-size: 11px; padding: 2px 8px; cursor: pointer; }
.json-btn { margin-left: auto; }
.trace-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 8px; }
.trace-item { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 8px 10px; display: flex; flex-direction: column; gap: 6px; }
.step-tag { font-size: 12px; font-weight: 600; color: #38bdf8; } .ms-tag { background: #0ea5e922; color: #7dd3fc; }
.bar-bg { height: 4px; background: #0f172a; border-radius: 4px; overflow: hidden; }
.bar-fill { height: 100%; background: linear-gradient(90deg, #38bdf8, #818cf8); }
.k-pill { background: #334155; color: #e2e8f0; }
.trace-json { margin: 0; font-size: 11px; line-height: 1.45; color: #cbd5e1; white-space: pre-wrap; word-break: break-all; max-height: 160px; overflow-y: auto; background: #0f172a; padding: 6px; border-radius: 6px; }
</style>
