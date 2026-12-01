<script setup lang="ts">
import { ref } from 'vue'
import { askQuestion, fetchMcpData, retrieveChunks, type PkulawHit, type SourceChunk, type TraceStep } from '../api/ragClient'
import RetrievalComparePanel from './RetrievalComparePanel.vue'
import TracePanel from './TracePanel.vue'

const props = defineProps<{ token: string; pkulawToken: string; configuredOnServer: boolean; onIngested: () => Promise<void> }>()
const emit = defineEmits<{ 'update:pkulawToken': [val: string] }>()

const QUICK_SCENARIOS = [
  { label: 'N 与 N+1 计算基数及三倍封顶', q: '劳动合同解除经济补偿金 N 和 N+1 的月工资基数怎么算？社平工资三倍封顶规则是什么？' },
  { label: '违法辞退主张 2N 赔偿金', q: '用人单位以不能胜任工作直接辞退未调岗培训，能否主张 2N 违法解除赔偿金？' },
  { label: '经济性裁员 vs 客观情况变化', q: '部门撤销或业务关停裁员，适用劳动合同法第40条客观情况发生重大变化还是第41条经济性裁员？' },
  { label: '裁员保护期（三期/医疗期/15年）', q: '哪些员工在裁员时受法律保护，用人单位不得依照第40条、第41条解除劳动合同？' },
  { label: '协商一致解除与未休年假折算', q: '协商一致解除劳动合同协议书要注意哪些陷阱？未休年假和年终奖怎么折算？' },
]

const question = ref(QUICK_SCENARIOS[0].q)
const timeliness = ref('现行有效')
const library = ref('')
const topK = ref(5)
const running = ref(false)
const importing = ref(false)
const statusMsg = ref('')
const errMsg = ref('')
const answer = ref('')
const traces = ref<TraceStep[]>([])
const sources = ref<SourceChunk[]>([])
const pkulawSources = ref<PkulawHit[]>([])

async function runSpecialCompare(withLlm: boolean) {
  const q = question.value.trim()
  if (!q || running.value) return
  running.value = true
  errMsg.value = ''
  statusMsg.value = ''
  try {
    const payload = {
      question: q, top_k: Math.max(5, topK.value), search_mode: 'hybrid',
      enable_pkulaw: true, pkulaw_token: props.pkulawToken.trim() || undefined,
    }
    const [ragRes, mcpRes] = await Promise.all([
      withLlm ? askQuestion(props.token, payload) : retrieveChunks(props.token, { ...payload, enable_pkulaw: false }),
      fetchMcpData(props.token, {
        query: q, top_k: Math.max(5, topK.value),
        endpoint_url: 'https://apim-gateway.pkulaw.com/mcp-law-search-service',
        tool_name: 'search_law_articles',
        pkulaw_token: props.pkulawToken.trim() || undefined,
        filters: { timeliness: timeliness.value || undefined, library: library.value || undefined },
      }),
    ])
    answer.value = 'answer' in ragRes && typeof ragRes.answer === 'string' ? ragRes.answer : ''
    traces.value = ragRes.traces
    sources.value = ragRes.sources
    pkulawSources.value = mcpRes.items || []
    if (mcpRes.error) errMsg.value = `法宝对照提示：${mcpRes.error}`
    statusMsg.value = `本地双路命中 ${sources.value.length} 条 · 法宝「search_law_articles」命中 ${pkulawSources.value.length} 条`
  } catch (e) {
    errMsg.value = e instanceof Error ? e.message : '检索失败'
  } finally {
    running.value = false
  }
}

async function importOfficialLaw() {
  if (importing.value) return
  importing.value = true
  errMsg.value = ''
  try {
    const res = await fetchMcpData(props.token, {
      query: '中华人民共和国劳动合同法 解除 经济补偿',
      top_k: 15,
      endpoint_url: 'https://apim-gateway.pkulaw.com/mcp-law-search-service',
      tool_name: 'search_law_articles',
      pkulaw_token: props.pkulawToken.trim() || undefined,
      filters: { timeliness: '现行有效', library: '中央' },
      ingest_to_rag: true,
    })
    if (res.error) errMsg.value = res.error
    else {
      statusMsg.value = `已从北大法宝同步 ${res.items.length} 条现行有效中央法条入库建索引`
      await props.onIngested()
    }
  } finally {
    importing.value = false
  }
}
</script>

<template>
  <div class="special-wrap">
    <div class="hero">
      <div>
        <h3>劳动法 / 裁员实务专项对照台</h3>
        <p class="sub">直连本地双路检索（Vector + BM25）与北大法宝官方 <code>search_law_articles</code>（现行有效法条正文）</p>
      </div>
      <button class="btn" :disabled="importing" @click="importOfficialLaw">
        {{ importing ? '同步法条中...' : '一键同步法宝《劳动合同法》核心法条入库' }}
      </button>
    </div>

    <div v-if="!configuredOnServer" class="tok-row">
      <span><strong>北大法宝 Token：</strong></span>
      <input
        :value="pkulawToken"
        type="password"
        class="inp flex1"
        placeholder="粘贴 mcp.pkulaw.com 获取的 ACCESS_TOKEN（自动保存）"
        @input="emit('update:pkulawToken', ($event.target as HTMLInputElement).value)"
      />
    </div>

    <div class="chips">
      <button v-for="s in QUICK_SCENARIOS" :key="s.label" class="chip" @click="question = s.q">{{ s.label }}</button>
    </div>

    <div class="query-box">
      <textarea v-model="question" rows="2" placeholder="输入具体裁员或劳动法问题..." @keydown.ctrl.enter="runSpecialCompare(false)" />
      <div class="bar">
        <select v-model="timeliness" class="inp">
          <option value="现行有效">时效性：现行有效</option>
          <option value="">时效性：不限</option>
        </select>
        <select v-model="library" class="inp">
          <option value="">法规库：中央 + 地方</option>
          <option value="中央">仅中央法规库</option>
          <option value="地方">仅地方法规库</option>
        </select>
        <label class="muted">条数(5~20) <input v-model.number="topK" type="number" min="5" max="20" class="inp num" /></label>
        <button class="btn btn-primary" :disabled="!question.trim() || running" @click="runSpecialCompare(false)">
          {{ running ? '双端检索中...' : '双端法条对照 (Ctrl+Enter)' }}
        </button>
        <button class="btn" :disabled="!question.trim() || running" @click="runSpecialCompare(true)">对照并生成解答</button>
        <span v-if="statusMsg" class="badge badge-ok">{{ statusMsg }}</span>
      </div>
    </div>

    <p v-if="errMsg" class="err">{{ errMsg }}</p>
    <TracePanel :traces="traces" />
    <section v-if="answer" class="ans-card"><h4>综合法律分析</h4><div class="ans-text">{{ answer }}</div></section>
    <RetrievalComparePanel :sources="sources" :pkulaw-sources="pkulawSources" :enable-pkulaw="true" />
  </div>
</template>

<style scoped>
.special-wrap, .query-box { display: flex; flex-direction: column; gap: 10px; }
.hero, .bar, .chips, .tok-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.chips, .bar { justify-content: flex-start; }
.hero h3 { margin: 0; font-size: 16px; } .sub { margin: 2px 0 0; font-size: 12px; color: var(--muted); }
.tok-row { background: #eff6ff; border: 1px solid #bfdbfe; padding: 8px 10px; border-radius: 8px; font-size: 12px; }
.chip { border: 1px solid #cbd5e1; background: #f8fafc; padding: 4px 10px; border-radius: 999px; font-size: 12px; cursor: pointer; }
.chip:hover { border-color: var(--primary); color: var(--primary); }
.query-box textarea { width: 100%; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: inherit; font-size: 14px; }
.inp { padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; }
.inp.num { width: 54px; } .flex1 { flex: 1; } .muted { font-size: 12px; color: var(--muted); }
.ans-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.ans-card h4 { margin: 0 0 6px; font-size: 14px; } .ans-text { font-size: 13px; white-space: pre-wrap; line-height: 1.6; }
.err { margin: 0; color: var(--err); font-size: 13px; }
</style>
