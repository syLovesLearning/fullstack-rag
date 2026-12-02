<script setup lang="ts">
import type { PkulawHit, SourceChunk } from '../api/ragClient'

defineProps<{
  sources: SourceChunk[]
  pkulawSources: PkulawHit[]
  enablePkulaw: boolean
  highlightedIdx?: number | null
}>()
</script>

<template>
  <div v-if="sources.length || pkulawSources.length" class="compare-grid" :class="{ dual: enablePkulaw }">
    <section class="col">
      <h3>本地双路融合命中 ({{ sources.length }})</h3>
      <div v-if="!sources.length" class="empty">本地知识库暂无命中切片</div>
      <div v-for="(s, idx) in sources" :key="s.chunk_id" :id="'cite-card-' + (idx + 1)" class="card" :class="{ hl: highlightedIdx === idx + 1 }">
        <div class="head">
          <strong>[{{ idx + 1 }}] {{ s.file_name }} #{{ s.chunk_index }}</strong>
          <div class="badges">
            <span v-if="s.vector_rank" class="badge badge-blue">向量 #{{ s.vector_rank }} ({{ s.vector_score }})</span>
            <span v-if="s.bm25_rank" class="badge badge-ok">BM25 #{{ s.bm25_rank }} ({{ s.bm25_score }})</span>
            <span class="badge badge-muted">综合 {{ s.score }}</span>
          </div>
        </div>
        <p>{{ s.content }}</p>
        <details v-if="s.context_text && s.context_text !== s.content" class="win-box">
          <summary>查看扩窗前后文</summary>
          <p class="win-txt">{{ s.context_text }}</p>
        </details>
      </div>
    </section>

    <section v-if="enablePkulaw" class="col">
      <h3>北大法宝 MCP 官方检索对照 ({{ pkulawSources.length }})</h3>
      <div v-if="!pkulawSources.length" class="empty">北大法宝未返回结果（可在上方 Trace 查看具体原因或 Token 状态）</div>
      <div v-for="p in pkulawSources" :key="p.rank" class="card pku-card">
        <div class="head">
          <strong>[法宝 #{{ p.rank }}] {{ p.title }}</strong>
          <span v-if="p.meta" class="badge badge-blue">{{ p.meta }}</span>
        </div>
        <p>{{ p.content }}</p>
      </div>
    </section>
  </div>
</template>

<style scoped>
.compare-grid { display: grid; grid-template-columns: 1fr; gap: 14px; }
.compare-grid.dual { grid-template-columns: 1fr 1fr; }
.col { display: flex; flex-direction: column; gap: 8px; }
.col h3 { margin: 0; font-size: 14px; }
.card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 11px; }
.card.hl { border-color: var(--primary); box-shadow: 0 0 0 2px #bfdbfe; }
.pku-card { background: #f0fdf4; border-color: #bbf7d0; }
.head, .badges { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.card p { margin: 6px 0 0; font-size: 13px; color: #334155; white-space: pre-wrap; line-height: 1.55; max-height: 240px; overflow-y: auto; }
.empty { color: var(--muted); font-size: 13px; padding: 16px; border: 1px dashed var(--border); border-radius: 8px; text-align: center; }
.win-box { margin-top: 6px; font-size: 12px; color: var(--muted); } .win-box summary { cursor: pointer; color: var(--primary); } .win-txt { background: #fff; padding: 6px; border-radius: 6px; border: 1px solid var(--border); }
@media (max-width: 1100px) { .compare-grid.dual { grid-template-columns: 1fr; } }
</style>
