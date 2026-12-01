<script setup lang="ts">
import type { TraceStep } from '../api/ragClient'

defineProps<{ traces: TraceStep[] }>()
</script>

<template>
  <section v-if="traces.length" class="trace-box">
    <div class="trace-header">
      <strong>全链路执行 Trace（向量模型调用 &amp; BM25 双路处置）</strong>
      <span class="muted">共 {{ traces.length }} 个阶段</span>
    </div>
    <div class="trace-list">
      <div v-for="t in traces" :key="t.step" class="trace-item">
        <div class="trace-top">
          <span class="step-tag">{{ t.title }}</span>
          <span class="badge badge-blue">{{ t.elapsed_ms }} ms</span>
        </div>
        <pre class="trace-json">{{ JSON.stringify(t.detail, null, 2) }}</pre>
      </div>
    </div>
  </section>
</template>

<style scoped>
.trace-box { background: #0f172a; color: #e2e8f0; border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
.trace-header { display: flex; justify-content: space-between; align-items: center; font-size: 13px; }
.muted { color: #94a3b8; font-size: 12px; }
.trace-list { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px; }
.trace-item { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 8px 10px; }
.trace-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px; }
.step-tag { font-size: 12px; font-weight: 600; color: #38bdf8; }
.trace-json { margin: 0; font-size: 11px; line-height: 1.45; color: #cbd5e1; white-space: pre-wrap; word-break: break-all; max-height: 150px; overflow-y: auto; }
</style>
