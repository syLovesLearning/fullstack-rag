<script setup lang="ts">
import { defineAsyncComponent, onMounted, ref, watch } from 'vue'
import {
  fetchPkulawStatus, listDocuments, retrieveChunks,
  type PkulawHit, type RagDocument, type RetrieveResponse, type SourceChunk,
} from '../api/ragClient'
import { streamAskQuestion } from '../api/ragStreamClient'
import ChatThreadPanel from '../components/ChatThreadPanel.vue'
import RetrievalComparePanel from '../components/RetrievalComparePanel.vue'
import { useChatHistory } from '../composables/useChatHistory'

const KnowledgeBaseView = defineAsyncComponent(() => import('../components/KnowledgeBaseView.vue'))
const CaseTableView = defineAsyncComponent(() => import('../components/CaseTableView.vue'))
const LawCaseGraphView = defineAsyncComponent(() => import('../components/LawCaseGraphView.vue'))
const ChunkInspector = defineAsyncComponent(() => import('../components/ChunkInspector.vue'))
const EvalManager = defineAsyncComponent(() => import('../components/EvalManager.vue'))

const props = defineProps<{ token: string }>()
type NavKey = 'hit' | 'kb' | 'cases' | 'graph' | 'chunks' | 'eval'
const NAV_ITEMS: { key: NavKey; title: string; desc: string }[] = [
  { key: 'hit', title: '双路问答 & Trace', desc: '多会话线程 + 引用下钻' },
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
const enableContextWindow = ref(false)
const autoMcpFallback = ref(false)
const minScore = ref(0)
const lastCaseSlots = ref<Record<string, string>>({})
const pkulawToken = ref(localStorage.getItem('pkulaw_mcp_token') || '')
const running = ref(false)
const errMsg = ref('')
const sources = ref<SourceChunk[]>([])
const pkulawSources = ref<PkulawHit[]>([])
const highlightedIdx = ref<number | null>(null)

const { threads, activeThreadId, activeThread, addRecord, buildHistoryPayload, createThread, switchThread, deleteThread, clearThreads } = useChatHistory()

async function refreshDocs() {
  try { docs.value = await listDocuments(props.token); docsLoaded.value = true } catch { /* ignore */ }
}

function inspectDoc(doc: RagDocument) { inspectedDoc.value = doc; activeNav.value = 'chunks' }
function jumpToAsk(prompt: string) { question.value = prompt; activeNav.value = 'hit' }
function citeSource(idx: number) { highlightedIdx.value = idx }

async function runQuery(mode: 'retrieve' | 'ask') {
  const q = question.value.trim()
  if (!q || running.value) return
  running.value = true; errMsg.value = ''
  try {
    const payload = {
      question: q, top_k: topK.value, search_mode: searchMode.value,
      doc_ids: selectedDocIds.value.length ? selectedDocIds.value : undefined,
      law_boost_weight: lawBoostWeight.value, enable_rerank: enableRerank.value,
      enable_context_window: enableContextWindow.value, min_score: minScore.value, auto_mcp_fallback: autoMcpFallback.value,
      enable_pkulaw: enablePkulaw.value, pkulaw_token: pkulawToken.value.trim() || undefined,
      history: buildHistoryPayload(),
    }
    if (mode === 'retrieve') {
      const res: RetrieveResponse = await retrieveChunks(props.token, payload)
      addRecord({
        mode, question: q, answer: '', metaInfo: `模式: ${res.search_mode} · Provider: ${res.provider} · 总耗时 ${res.elapsed_ms} ms`,
        elapsedMs: res.elapsed_ms, rewrittenQuery: res.rewritten_query ?? null,
        refused: Boolean(res.refused), mcpFallback: Boolean(res.mcp_fallback_triggered),
        traces: res.traces, sources: res.sources, pkulawSources: res.pkulaw_sources || [],
      })
      sources.value = res.sources; pkulawSources.value = res.pkulaw_sources || []; lastCaseSlots.value = res.case_slots || {}; highlightedIdx.value = null
    } else {
      let rec: ReturnType<typeof addRecord> | null = null
      await streamAskQuestion(props.token, payload, {
        onRetrieval: (res) => {
          rec = addRecord({
            mode, question: q, answer: '', metaInfo: `模式: ${res.search_mode} · Provider: ${res.provider}`,
            elapsedMs: res.elapsed_ms, rewrittenQuery: res.rewritten_query ?? null,
            refused: Boolean(res.refused), mcpFallback: Boolean(res.mcp_fallback_triggered),
            traces: res.traces, sources: res.sources, pkulawSources: res.pkulaw_sources || [],
          })
          sources.value = res.sources; pkulawSources.value = res.pkulaw_sources || []; lastCaseSlots.value = res.case_slots || {}; highlightedIdx.value = null
        },
        onDelta: (chunk) => { if (rec) rec.answer += chunk },
        onDone: ({ elapsed_ms, trace }) => {
          if (!rec) return
          rec.elapsedMs = elapsed_ms
          if (trace) rec.traces = [...rec.traces, trace]
        },
      })
    }
  } catch (e) { errMsg.value = e instanceof Error ? e.message : '请求失败' }
  finally { running.value = false }
}

watch(activeNav, (nav) => {
  if ((nav === 'cases' || nav === 'eval') && !docsLoaded.value) void refreshDocs()
})
onMounted(() => { void fetchPkulawStatus(props.token).catch(() => {}) })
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
          <strong>会话线程 ({{ threads.length }}/10)</strong>
          <button class="mini-btn" @click="createThread">＋ 新建</button>
        </div>
        <div class="hist-list">
          <div v-for="t in threads" :key="t.id" class="hist-item" :class="{ active: activeThreadId === t.id }" @click="switchThread(t.id)">
            <div class="h-q" :title="t.title">{{ t.title }}</div>
            <div class="h-meta">
              <span>{{ t.messages.length }} 轮 · {{ t.updatedAt }}</span>
              <button class="del-btn" @click.stop="deleteThread(t.id)">删</button>
            </div>
          </div>
        </div>
        <button v-if="threads.some((t) => t.messages.length)" class="clear-btn" @click="clearThreads">清空全部会话</button>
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
          <label class="chk"><input v-model="enableRerank" type="checkbox" /> Rerank</label>
          <label class="chk"><input v-model="enableContextWindow" type="checkbox" /> 相邻扩窗</label>
          <label class="chk">低分阈值 <input v-model.number="minScore" type="number" min="0" max="1" step="0.05" class="num" /></label>
          <label class="chk"><input v-model="autoMcpFallback" type="checkbox" /> MCP兜底</label>
          <label class="chk"><input v-model="enablePkulaw" type="checkbox" /> 北大法宝对照</label>
        </div>
        <div v-if="Object.keys(lastCaseSlots).length" class="slots-bar">
          <span v-for="(v, k) in lastCaseSlots" :key="k" class="badge badge-blue">{{ k }}: {{ v }}</span>
        </div>
        <div class="ask-box">
          <textarea v-model="question" rows="2" placeholder="输入检索词或追问（自动携带当前线程上下文）..." @keydown.ctrl.enter="runQuery('retrieve')" />
          <div class="toolbar">
            <button class="btn btn-primary" :disabled="!question.trim() || running" @click="runQuery('retrieve')">双路召回 &amp; Trace</button>
            <button class="btn" :disabled="!question.trim() || running" @click="runQuery('ask')">RAG 问答</button>
          </div>
        </div>
        <p v-if="errMsg" class="err">{{ errMsg }}</p>
        <ChatThreadPanel :messages="activeThread.messages" @cite="citeSource" />
        <section class="cite-src">
          <div class="src-head">
            <strong>引用来源下钻</strong>
            <span v-if="highlightedIdx" class="muted">当前高亮 [{{ highlightedIdx }}] 号来源</span>
          </div>
          <RetrievalComparePanel :sources="sources" :pkulaw-sources="pkulawSources" :enable-pkulaw="enablePkulaw" :highlighted-idx="highlightedIdx" />
        </section>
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
.scope-box { cursor: pointer; font-size: 12px; } .scope-box:hover { border-color: var(--primary); } .main-panel { padding: 16px; display: flex; flex-direction: column; gap: 12px; min-height: 82vh; }
.nav-btn { text-align: left; border: 1px solid transparent; background: transparent; padding: 8px 10px; border-radius: 8px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.nav-btn:hover { background: #f8fafc; } .nav-btn.active { background: var(--primary-soft); border-color: #bfdbfe; } .nav-t { font-size: 13px; font-weight: 600; color: var(--text); } .nav-btn.active .nav-t { color: var(--primary); } .nav-d, .muted { font-size: 11px; color: var(--muted); }
.hist-head, .h-meta, .toolbar, .src-head, .slots-bar { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; } .toolbar, .slots-bar { justify-content: flex-start; } .hist-list { max-height: 36vh; overflow-y: auto; }
.hist-item { border: 1px solid var(--border); border-radius: 8px; padding: 7px 8px; cursor: pointer; display: flex; flex-direction: column; gap: 4px; } .hist-item.active { border-color: var(--primary); background: var(--primary-soft); } .h-q { font-size: 12px; font-weight: 500; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.h-meta { font-size: 10px; color: var(--muted); } .del-btn { border: none; background: transparent; color: var(--err); cursor: pointer; font-size: 11px; padding: 0; } .sel, .num { padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; } .num { width: 50px; } .chk { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.ask-box textarea { width: 100%; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: inherit; font-size: 14px; } .mini-btn, .clear-btn { border: 1px solid var(--border); background: transparent; color: var(--text); border-radius: 6px; font-size: 11px; padding: 2px 8px; cursor: pointer; } .clear-btn { color: var(--muted); margin-top: 4px; } .cite-src { border-top: 1px dashed var(--border); padding-top: 10px; } .src-head { justify-content: flex-start; margin-bottom: 8px; } .src-head strong { font-size: 13px; } .err { margin: 0; color: var(--err); font-size: 12px; } @media (max-width: 900px) { .shell { grid-template-columns: 1fr; } }
</style>