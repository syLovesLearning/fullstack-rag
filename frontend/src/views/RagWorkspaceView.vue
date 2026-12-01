<script setup lang="ts">
import { defineAsyncComponent, onMounted, ref, watch } from 'vue'
import {
  askQuestion, fetchPkulawStatus, listDocuments, retrieveChunks,
  type PkulawHit, type RagDocument, type SourceChunk, type TraceStep,
} from '../api/ragClient'
import RetrievalComparePanel from '../components/RetrievalComparePanel.vue'
import TracePanel from '../components/TracePanel.vue'
import { useChatHistory, type ChatRecord } from '../composables/useChatHistory'

const KnowledgeBaseView = defineAsyncComponent(() => import('../components/KnowledgeBaseView.vue'))
const CaseTableView = defineAsyncComponent(() => import('../components/CaseTableView.vue'))
const LawCaseGraphView = defineAsyncComponent(() => import('../components/LawCaseGraphView.vue'))
const ChunkInspector = defineAsyncComponent(() => import('../components/ChunkInspector.vue'))
const EvalManager = defineAsyncComponent(() => import('../components/EvalManager.vue'))

const props = defineProps<{ token: string }>()
type NavKey = 'hit' | 'kb' | 'cases' | 'graph' | 'chunks' | 'eval'
const NAV_ITEMS: { key: NavKey; title: string; desc: string }[] = [
  { key: 'hit', title: '双路问答 & Trace', desc: '多轮历史 + Trace 诊断' },
  { key: 'kb', title: '本地知识库管理', desc: '分页检索 / 上传 / 限定范围' },
  { key: 'cases', title: '案例台账总览', desc: '分页筛选 / 诉求判定链' },
  { key: 'graph', title: '法条→案例图谱', desc: '完整法条正文与裁判下钻' },
  { key: 'chunks', title: '切片检视器', desc: '检查结构化分块质量' },
  { key: 'eval', title: '测试集与评测门禁', desc: '命中率回归基线' },
]

const activeNav = ref<NavKey>('hit')
const docs = ref<RagDocument[]>([])
const docsLoaded = ref(false)
const selectedDocIds = ref<string[]>([])
const inspectedDoc = ref<RagDocument | null>(null)
const question = ref('')
const searchMode = ref<'hybrid' | 'vector' | 'bm25'>('hybrid')
const topK = ref(5)
const lawBoostWeight = ref(0.35)
const enablePkulaw = ref(false)
const enableRerank = ref(false)
const pkulawToken = ref(localStorage.getItem('pkulaw_mcp_token') || '')
const running = ref(false)
const answer = ref('')
const metaInfo = ref('')
const totalElapsedMs = ref(0)
const rewrittenQuery = ref<string | null>(null)
const refused = ref(false)
const mcpFallback = ref(false)
const traces = ref<TraceStep[]>([])
const sources = ref<SourceChunk[]>([])
const pkulawSources = ref<PkulawHit[]>([])
const errMsg = ref('')
const activeRecordId = ref('')
const { records, addRecord, buildHistoryPayload, removeRecord, clearHistory } = useChatHistory()

async function refreshDocs() {
  try { docs.value = await listDocuments(props.token); docsLoaded.value = true } catch { /* ignore */ }
}

function inspectDoc(doc: RagDocument) { inspectedDoc.value = doc; activeNav.value = 'chunks' }
function jumpToAsk(prompt: string) { question.value = prompt; activeNav.value = 'hit' }

function replayRecord(rec: ChatRecord) {
  activeRecordId.value = rec.id
  question.value = rec.question
  answer.value = rec.answer
  metaInfo.value = rec.metaInfo
  totalElapsedMs.value = rec.elapsedMs
  rewrittenQuery.value = rec.rewrittenQuery
  refused.value = rec.refused
  mcpFallback.value = rec.mcpFallback
  traces.value = rec.traces
  sources.value = rec.sources
  pkulawSources.value = rec.pkulawSources
}

async function runQuery(mode: 'retrieve' | 'ask') {
  const q = question.value.trim()
  if (!q || running.value) return
  running.value = true; errMsg.value = ''
  try {
    const payload = {
      question: q, top_k: topK.value, search_mode: searchMode.value,
      doc_ids: selectedDocIds.value.length ? selectedDocIds.value : undefined,
      law_boost_weight: lawBoostWeight.value, enable_rerank: enableRerank.value,
      enable_pkulaw: enablePkulaw.value, pkulaw_token: pkulawToken.value.trim() || undefined,
      history: buildHistoryPayload(),
    }
    const res = mode === 'retrieve' ? await retrieveChunks(props.token, payload) : await askQuestion(props.token, payload)
    const ans = 'answer' in res ? res.answer : ''
    const meta = `模式: ${res.search_mode} · Provider: ${res.provider} · 总耗时 ${res.elapsed_ms} ms`
    const saved = addRecord({
      mode, question: q, answer: ans, metaInfo: meta, elapsedMs: res.elapsed_ms,
      rewrittenQuery: res.rewritten_query ?? null, refused: Boolean(res.refused),
      mcpFallback: Boolean(res.mcp_fallback_triggered), traces: res.traces,
      sources: res.sources, pkulawSources: res.pkulaw_sources || [],
    })
    replayRecord(saved)
  } catch (e) { errMsg.value = e instanceof Error ? e.message : '请求失败' }
  finally { running.value = false }
}

watch(activeNav, (nav) => {
  if ((nav === 'cases' || nav === 'eval') && !docsLoaded.value) void refreshDocs()
})
onMounted(() => {
  void fetchPkulawStatus(props.token).catch(() => {})
  if (records.value.length) replayRecord(records.value[0])
})
</script>

<template>
  <div class="shell">
    <aside class="sidebar">
      <nav class="nav-menu">
        <button v-for="item in NAV_ITEMS" :key="item.key" class="nav-btn" :class="{ active: activeNav === item.key }" @click="activeNav = item.key">
          <span class="nav-t">{{ item.title }}</span>
          <span class="nav-d">{{ item.desc }}</span>
        </button>
      </nav>
      <div class="scope-box" @click="activeNav = 'kb'">
        <strong>检索范围限定</strong>
        <span class="muted">{{ selectedDocIds.length ? `已勾选 ${selectedDocIds.length} 篇文档` : '全部已就绪文档（点此管理）' }}</span>
      </div>
      <div v-if="activeNav === 'hit'" class="hist-box">
        <div class="hist-head">
          <strong>对话 &amp; Trace 历史 ({{ records.length }})</strong>
          <button v-if="records.length" class="del-btn" @click="clearHistory">清空</button>
        </div>
        <div v-if="!records.length" class="empty">暂无历史记录</div>
        <div class="hist-list">
          <div v-for="r in records" :key="r.id" class="hist-item" :class="{ active: activeRecordId === r.id }" @click="replayRecord(r)">
            <div class="h-q" :title="r.question">{{ r.question }}</div>
            <div class="h-meta">
              <span>{{ r.mode === 'ask' ? '问答' : '召回' }} · {{ r.elapsedMs }}ms · {{ r.createdAt }}</span>
              <button class="del-btn" @click.stop="removeRecord(r.id)">删</button>
            </div>
          </div>
        </div>
      </div>
    </aside>
    <main class="main-panel">
      <template v-if="activeNav === 'hit'">
        <div class="toolbar">
          <select v-model="searchMode" class="sel">
            <option value="hybrid">双路融合 (Vector + BM25)</option>
            <option value="vector">仅向量召回</option>
            <option value="bm25">仅关键词召回</option>
          </select>
          <label class="chk">Top-K <input v-model.number="topK" type="number" min="1" max="20" class="num" /></label>
          <label class="chk">法条权重 <input v-model.number="lawBoostWeight" type="number" min="0" max="2" step="0.05" class="num" /></label>
          <label class="chk"><input v-model="enableRerank" type="checkbox" /> Rerank 精排</label>
          <label class="chk"><input v-model="enablePkulaw" type="checkbox" /> 北大法宝对照</label>
        </div>
        <div class="ask-box">
          <textarea v-model="question" rows="2" placeholder="输入检索词或追问（自动携带多轮上下文，Ctrl+Enter 召回）..." @keydown.ctrl.enter="runQuery('retrieve')" />
          <div class="toolbar">
            <button class="btn btn-primary" :disabled="!question.trim() || running" @click="runQuery('retrieve')">双路召回 &amp; Trace</button>
            <button class="btn" :disabled="!question.trim() || running" @click="runQuery('ask')">RAG 问答</button>
            <span v-if="metaInfo" class="muted">{{ metaInfo }}</span>
          </div>
        </div>
        <p v-if="errMsg" class="err">{{ errMsg }}</p>
        <TracePanel :traces="traces" :total-elapsed-ms="totalElapsedMs" :rewritten-query="rewrittenQuery" :refused="refused" :mcp-fallback="mcpFallback" />
        <section v-if="answer" class="ans-card"><h3>回答</h3><div class="ans-text">{{ answer }}</div></section>
        <RetrievalComparePanel :sources="sources" :pkulaw-sources="pkulawSources" :enable-pkulaw="enablePkulaw" />
      </template>
      <KnowledgeBaseView v-else-if="activeNav === 'kb'" :token="token" v-model:selected-doc-ids="selectedDocIds" @inspect="inspectDoc" @changed="docsLoaded = false" />
      <CaseTableView v-else-if="activeNav === 'cases'" :token="token" :docs="docs" :on-refresh="refreshDocs" :on-inspect="inspectDoc" />
      <LawCaseGraphView v-else-if="activeNav === 'graph'" :token="token" @ask-law="jumpToAsk" />
      <ChunkInspector v-else-if="activeNav === 'chunks'" :token="token" :doc="inspectedDoc" />
      <EvalManager v-else :token="token" :docs="docs" :search-mode="searchMode" :top-k="topK" />
    </main>
  </div>
</template>

<style scoped>
.shell { display: grid; grid-template-columns: 260px 1fr; gap: 14px; padding: 14px; max-width: 1600px; margin: 0 auto; align-items: start; }
.sidebar, .nav-menu, .scope-box, .hist-box, .hist-list, .ask-box { display: flex; flex-direction: column; gap: 8px; }
.nav-menu, .scope-box, .hist-box, .main-panel { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.scope-box { cursor: pointer; font-size: 12px; } .scope-box:hover { border-color: var(--primary); }
.main-panel { padding: 16px; display: flex; flex-direction: column; gap: 12px; min-height: 82vh; }
.nav-btn { text-align: left; border: 1px solid transparent; background: transparent; padding: 8px 10px; border-radius: 8px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.nav-btn:hover { background: #f8fafc; } .nav-btn.active { background: var(--primary-soft); border-color: #bfdbfe; }
.nav-t { font-size: 13px; font-weight: 600; color: var(--text); } .nav-btn.active .nav-t { color: var(--primary); }
.nav-d, .muted { font-size: 11px; color: var(--muted); }
.hist-head, .h-meta, .toolbar { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.toolbar { justify-content: flex-start; } .hist-list { max-height: 36vh; overflow-y: auto; }
.hist-item { border: 1px solid var(--border); border-radius: 8px; padding: 7px 8px; cursor: pointer; display: flex; flex-direction: column; gap: 4px; }
.hist-item.active { border-color: var(--primary); background: var(--primary-soft); }
.h-q { font-size: 12px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.h-meta { font-size: 10px; color: var(--muted); } .del-btn { border: none; background: transparent; color: var(--err); cursor: pointer; font-size: 11px; padding: 0; }
.sel, .num { padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; } .num { width: 50px; }
.chk { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.ask-box textarea { width: 100%; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: inherit; font-size: 14px; }
.ans-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 12px; } .ans-card h3 { margin: 0 0 6px; font-size: 14px; }
.ans-text { font-size: 13px; white-space: pre-wrap; line-height: 1.6; } .err { margin: 0; color: var(--err); font-size: 12px; } .empty { text-align: center; color: var(--muted); font-size: 12px; padding: 8px 0; }
@media (max-width: 900px) { .shell { grid-template-columns: 1fr; } }
</style>
