<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { fetchLawGraph, type CaseNode, type LawGraphResponse, type LawNode } from '../api/lawGraphClient'

const props = defineProps<{ token: string }>()
const emit = defineEmits<{ (e: 'ask-law', prompt: string): void }>()

const loading = ref(false)
const errMsg = ref('')
const keyword = ref('')
const copiedLaw = ref(false)
const favorFilter = ref<'all' | 'employee' | 'employer' | 'partial'>('all')
const graph = ref<LawGraphResponse>({ laws: [], cases: [], edges: [] })
const selectedLawId = ref('')
const selectedDocId = ref('')

const FAVOR_LABEL: Record<string, string> = { employee: '偏劳动者', employer: '偏单位', partial: '部分支持', unknown: '待判定' }

const filteredLaws = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  return kw ? graph.value.laws.filter((l) => l.label.toLowerCase().includes(kw) || l.full_text.toLowerCase().includes(kw)) : graph.value.laws
})
const activeLaw = computed<LawNode | null>(() => filteredLaws.value.find((l) => l.law_id === selectedLawId.value) || filteredLaws.value[0] || null)
const linkedCases = computed<CaseNode[]>(() => {
  if (!activeLaw.value) return []
  const ids = new Set(graph.value.edges.filter((e) => e.law_id === activeLaw.value!.law_id).map((e) => e.doc_id))
  return graph.value.cases.filter((c) => ids.has(c.doc_id) && (favorFilter.value === 'all' || c.favor_party === favorFilter.value))
})
const activeCase = computed<CaseNode | null>(() => linkedCases.value.find((c) => c.doc_id === selectedDocId.value) || linkedCases.value[0] || null)

const svgHeight = computed(() => Math.max(220, linkedCases.value.length * 64 + 24))
const curvePaths = computed(() => {
  const startY = svgHeight.value / 2
  return linkedCases.value.map((c, idx) => {
    const endY = 38 + idx * 64
    return { docId: c.doc_id, active: activeCase.value?.doc_id === c.doc_id, favor: c.favor_party, d: `M 16 ${startY} C 75 ${startY}, 85 ${endY}, 144 ${endY}` }
  })
})

function pct(n: number, total: number): string { return total > 0 ? `${Math.round((n / total) * 100)}%` : '0%' }

async function copyLawText() {
  if (!activeLaw.value?.full_text) return
  try {
    await navigator.clipboard.writeText(`${activeLaw.value.label}
${activeLaw.value.full_text}`)
    copiedLaw.value = true
    window.setTimeout(() => { copiedLaw.value = false }, 1500)
  } catch { /* ignore */ }
}

function askWithLaw() {
  if (!activeLaw.value) return
  const caseHint = activeCase.value ? `，并结合案例《${activeCase.value.file_name}》的裁判逻辑` : ''
  emit('ask-law', `请解析${activeLaw.value.label}的适用条件与裁判要点${caseHint}。`)
}

async function loadGraph() {
  loading.value = true; errMsg.value = ''
  try {
    graph.value = await fetchLawGraph(props.token, 12, 20)
    if (graph.value.laws.length && !selectedLawId.value) selectedLawId.value = graph.value.laws[0].law_id
  } catch (e) { errMsg.value = e instanceof Error ? e.message : '图谱加载失败' }
  finally { loading.value = false }
}

watch(activeLaw, (law) => { if (law) selectedLawId.value = law.law_id })
watch(linkedCases, (list) => { selectedDocId.value = list[0]?.doc_id || '' })
onMounted(loadGraph)
</script>

<template>
  <div class="g-wrap">
    <div class="g-head">
      <div class="g-filters">
        <input v-model="keyword" class="inp" placeholder="过滤法条名称 / 条号 / 原文..." />
        <button v-for="f in (['all', 'employee', 'employer', 'partial'] as const)" :key="f" class="pill" :class="{ active: favorFilter === f }" @click="favorFilter = f">
          {{ f === 'all' ? '全部倾向' : FAVOR_LABEL[f] }}
        </button>
      </div>
      <button class="btn" :disabled="loading" @click="loadGraph">{{ loading ? '加载中...' : '刷新图谱' }}</button>
    </div>
    <p v-if="errMsg" class="err">{{ errMsg }}</p>
    <div v-if="!filteredLaws.length && !loading" class="empty">暂无关联实体法条的已就绪案例，请先上传文书并完成抽取。</div>
    <div v-else class="g-grid">
      <section class="col">
        <h4>1. 高频实体法条 ({{ filteredLaws.length }})</h4>
        <div v-for="law in filteredLaws" :key="law.law_id" class="node-card" :class="{ active: activeLaw?.law_id === law.law_id }" @click="selectedLawId = law.law_id">
          <div class="row-top"><strong>{{ law.label }}</strong><span class="badge badge-blue">{{ law.case_count }}案</span></div>
          <div class="bar-track" :title="`劳动者:${law.favor_stats.employee} 单位:${law.favor_stats.employer} 部分:${law.favor_stats.partial}`">
            <span class="seg-emp" :style="{ width: pct(law.favor_stats.employee, law.case_count) }" />
            <span class="seg-com" :style="{ width: pct(law.favor_stats.employer, law.case_count) }" />
            <span class="seg-par" :style="{ width: pct(law.favor_stats.partial, law.case_count) }" />
          </div>
        </div>
      </section>
      <section class="col mid">
        <h4>2. 法条原文 &amp; 案例关联 ({{ linkedCases.length }})</h4>
        <div v-if="activeLaw" class="law-card">
          <div class="row-top">
            <strong>{{ activeLaw.label }}</strong>
            <div class="row-ops">
              <span v-if="activeLaw.source_file" class="src-tag">{{ activeLaw.source_file }}<template v-if="activeLaw.source_chunk_index != null"> #{{ activeLaw.source_chunk_index }}</template></span>
              <button v-if="activeLaw.full_text" class="btn mini" @click="copyLawText">{{ copiedLaw ? '已复制' : '复制法条' }}</button>
            </div>
          </div>
          <div v-if="activeLaw.full_text" class="law-body">{{ activeLaw.full_text }}</div>
          <div v-else class="law-empty">本地知识库暂未入库《{{ activeLaw.law_name }}》全文，当前仅展示案例引用锚点。</div>
        </div>
        <div v-if="activeLaw" class="svg-stage">
          <div class="anchor-box">{{ activeLaw.label }}</div>
          <svg class="wires" :viewBox="`0 0 160 ${svgHeight}`" :style="{ height: svgHeight + 'px' }">
            <path v-for="p in curvePaths" :key="p.docId" :d="p.d" class="wire" :class="[p.favor, { active: p.active }]" />
          </svg>
          <div class="case-col">
            <div v-for="c in linkedCases" :key="c.doc_id" class="case-node" :class="{ active: activeCase?.doc_id === c.doc_id }" @click="selectedDocId = c.doc_id">
              <span class="c-name" :title="c.file_name">{{ c.file_name }}</span>
              <span class="badge" :class="'f-' + c.favor_party">{{ FAVOR_LABEL[c.favor_party] }}</span>
            </div>
          </div>
        </div>
      </section>
      <section class="col">
        <div class="row-top">
          <h4>3. 裁判逻辑下钻</h4>
          <button v-if="activeLaw" class="btn btn-primary mini" @click="askWithLaw">带此法条去问答</button>
        </div>
        <div v-if="activeCase" class="detail-box">
          <div class="row-top"><strong>{{ activeCase.file_name }}</strong><span class="badge" :class="'f-' + activeCase.favor_party">{{ FAVOR_LABEL[activeCase.favor_party] }}</span></div>
          <p class="reason">{{ activeCase.favor_reason || '暂无胜败依据摘要' }}</p>
          <div v-for="(it, idx) in activeCase.claim_items" :key="idx" class="chain-item">
            <div><b>诉求：</b>{{ it.claim }}</div>
            <div v-if="it.key_fact"><b>事实：</b>{{ it.key_fact }}</div>
            <div v-if="it.citation"><b>法条：</b>{{ it.citation }}</div>
            <div v-if="it.outcome"><b>判项：</b>{{ it.outcome }}</div>
          </div>
          <div v-if="!activeCase.claim_items.length && activeCase.outcomes.length" class="chain-item"><b>判项：</b>{{ activeCase.outcomes.join('；') }}</div>
        </div>
      </section>
    </div>
  </div>
</template>

<style scoped>
.g-wrap, .col, .case-col, .detail-box { display: flex; flex-direction: column; gap: 8px; }
.g-head, .g-filters, .row-top, .row-ops { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.g-filters, .row-ops { justify-content: flex-start; } .inp { padding: 6px 10px; border: 1px solid var(--border); border-radius: 8px; font-size: 12px; width: 210px; }
.pill { border: 1px solid var(--border); background: #fff; padding: 4px 10px; border-radius: 999px; font-size: 12px; cursor: pointer; }
.pill.active { background: var(--primary-soft); color: var(--primary); border-color: #93c5fd; font-weight: 600; }
.g-grid { display: grid; grid-template-columns: 230px 1fr 300px; gap: 12px; align-items: start; }
.col { background: #f8fafc; border: 1px solid var(--border); border-radius: 10px; padding: 10px; } .col h4 { margin: 0; font-size: 13px; }
.law-card { background: #fff; border: 1px solid #bfdbfe; border-radius: 8px; padding: 9px 10px; display: flex; flex-direction: column; gap: 6px; }
.law-body { font-size: 12px; line-height: 1.6; color: var(--text); white-space: pre-wrap; max-height: 150px; overflow-y: auto; background: #f8fafc; padding: 8px; border-radius: 6px; }
.law-empty, .src-tag { font-size: 11px; color: var(--muted); }
.node-card, .case-node, .chain-item { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 8px; cursor: pointer; font-size: 12px; }
.node-card.active, .case-node.active { border-color: var(--primary); background: var(--primary-soft); }
.bar-track { height: 6px; background: #e5e7eb; border-radius: 4px; overflow: hidden; display: flex; margin-top: 6px; }
.seg-emp { background: #16a34a; } .seg-com { background: #dc2626; } .seg-par { background: #d97706; }
.svg-stage { display: grid; grid-template-columns: 120px 150px 1fr; align-items: center; }
.anchor-box { background: var(--primary); color: #fff; padding: 10px 8px; border-radius: 8px; font-size: 12px; font-weight: 600; text-align: center; }
.wires { width: 150px; overflow: visible; }
.wire { fill: none; stroke: #cbd5e1; stroke-width: 1.8; } .wire.employee { stroke: #86efac; } .wire.employer { stroke: #fca5a5; } .wire.partial { stroke: #fcd34d; }
.wire.active { stroke: var(--primary); stroke-width: 2.8; }
.case-node { height: 54px; display: flex; align-items: center; justify-content: space-between; gap: 6px; }
.c-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; max-width: 170px; }
.f-employee { background: var(--ok-soft); color: var(--ok); } .f-employer { background: var(--err-soft); color: var(--err); }
.f-partial { background: var(--warn-soft); color: var(--warn); } .f-unknown { background: #f3f4f6; color: var(--muted); }
.reason { margin: 0; font-size: 12px; color: var(--muted); } .btn.mini { padding: 3px 8px; font-size: 11px; }
.err { margin: 0; color: var(--err); font-size: 12px; } .empty { text-align: center; color: var(--muted); padding: 24px; font-size: 13px; }
@media (max-width: 1100px) { .g-grid { grid-template-columns: 1fr; } .svg-stage { grid-template-columns: 1fr; } .wires { display: none; } }
</style>
