<script setup lang="ts">
import { defineAsyncComponent, nextTick, onMounted, ref, watch } from 'vue'
import {
  fetchPkulawStatus, listDocuments, retrieveChunks,
  type PkulawHit, type RagDocument, type RetrieveResponse, type SourceChunk,
} from '../api/ragClient'
import { streamAskQuestion } from '../api/ragStreamClient'
import ChatThreadPanel from '../components/ChatThreadPanel.vue'
import RetrievalComparePanel from '../components/RetrievalComparePanel.vue'
import WorkspaceSidebar, { type NavKey } from '../components/WorkspaceSidebar.vue'
import { useChatHistory, type ChatRecord } from '../composables/useChatHistory'

const KnowledgeBaseView = defineAsyncComponent(() => import('../components/KnowledgeBaseView.vue'))
const CaseTableView = defineAsyncComponent(() => import('../components/CaseTableView.vue'))
const LawCaseGraphView = defineAsyncComponent(() => import('../components/LawCaseGraphView.vue'))
const ChunkInspector = defineAsyncComponent(() => import('../components/ChunkInspector.vue'))
const EvalManager = defineAsyncComponent(() => import('../components/EvalManager.vue'))

const props = defineProps<{ token: string }>()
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
const answerStyle = ref<'standard' | 'synthesis'>('standard')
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

const { threads, activeThreadId, activeThread, addRecord, patchRecord, buildHistoryPayload, createThread, switchThread, deleteThread, clearThreads } = useChatHistory(props.token)

async function refreshDocs() {
  try { docs.value = await listDocuments(props.token); docsLoaded.value = true } catch { /* ignore */ }
}

function inspectDoc(doc: RagDocument) { inspectedDoc.value = doc; activeNav.value = 'chunks' }
function jumpToAsk(prompt: string) { question.value = prompt; activeNav.value = 'hit' }
function citeSource(idx: number, msg?: ChatRecord) {
  // fix-002：切换为该轮历史消息自身的来源，并平滑滚动到对应来源卡片
  if (msg?.sources?.length) {
    sources.value = msg.sources
    pkulawSources.value = msg.pkulawSources || []
  }
  highlightedIdx.value = idx
  void nextTick(() => document.getElementById(`cite-card-${idx}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }))
}

async function runQuery(mode: 'retrieve' | 'ask') {
  const q = question.value.trim()
  if (!q || running.value) return
  running.value = true; errMsg.value = ''; question.value = ''
  const rec = addRecord({
    mode, question: q, answer: '', metaInfo: '请求已发出…', elapsedMs: 0,
    rewrittenQuery: null, refused: false, mcpFallback: false, traces: [], sources: [], pkulawSources: [],
    streaming: true, statusText: mode === 'ask' ? '正在检索本地法条与案例，即将开始流式回答…' : '正在执行多路召回与 Trace 分析…',
  })
  try {
    const payload = {
      question: q, top_k: topK.value, search_mode: searchMode.value,
      doc_ids: selectedDocIds.value.length ? selectedDocIds.value : undefined,
      law_boost_weight: lawBoostWeight.value, enable_rerank: enableRerank.value,
      enable_context_window: enableContextWindow.value, min_score: minScore.value, auto_mcp_fallback: autoMcpFallback.value,
      answer_style: answerStyle.value,
      enable_pkulaw: enablePkulaw.value, pkulaw_token: pkulawToken.value.trim() || undefined,
      history: buildHistoryPayload(),
    }
    if (mode === 'retrieve') {
      const res: RetrieveResponse = await retrieveChunks(props.token, payload)
      patchRecord(rec.id, (m) => {
        m.metaInfo = `模式: ${res.search_mode} · Provider: ${res.provider} · 总耗时 ${res.elapsed_ms} ms`
        m.elapsedMs = res.elapsed_ms; m.rewrittenQuery = res.rewritten_query ?? null
        m.refused = Boolean(res.refused); m.mcpFallback = Boolean(res.mcp_fallback_triggered)
        m.traces = res.traces; m.sources = res.sources; m.pkulawSources = res.pkulaw_sources || []
        m.caseCards = res.case_cards || []
        m.streaming = false; m.statusText = ''
      }, true)
      sources.value = res.sources; pkulawSources.value = res.pkulaw_sources || []; lastCaseSlots.value = res.case_slots || {}; highlightedIdx.value = null
    } else {
      await streamAskQuestion(props.token, payload, {
        onRetrieval: (res) => {
          patchRecord(rec.id, (m) => {
            m.metaInfo = `模式: ${res.search_mode} · Provider: ${res.provider}`
            m.elapsedMs = res.elapsed_ms; m.rewrittenQuery = res.rewritten_query ?? null
            m.refused = Boolean(res.refused); m.mcpFallback = Boolean(res.mcp_fallback_triggered)
            m.traces = res.traces; m.sources = res.sources; m.pkulawSources = res.pkulaw_sources || []
            m.caseCards = res.case_cards || []
            m.statusText = `已命中 ${res.sources.length} 条参考片段（检索耗时 ${res.elapsed_ms}ms），正在等待模型首字响应…`
          }, true)
          sources.value = res.sources; pkulawSources.value = res.pkulaw_sources || []; lastCaseSlots.value = res.case_slots || {}; highlightedIdx.value = null
        },
        onDelta: (chunk) => { patchRecord(rec.id, (m) => { m.answer += chunk; m.statusText = '正在流式生成…' }) },
        onDone: ({ elapsed_ms, ttft_ms, trace }) => {
          patchRecord(rec.id, (m) => {
            m.streaming = false; m.statusText = ''; m.elapsedMs = elapsed_ms
            if (ttft_ms !== undefined) m.ttftMs = ttft_ms
            if (trace) m.traces = [...m.traces, trace]
          }, true)
        },
      })
    }
  } catch (e) {
    const msg = e instanceof Error ? e.message : '请求失败'
    errMsg.value = msg
    patchRecord(rec.id, (m) => { m.streaming = false; m.statusText = ''; if (!m.answer) m.answer = `请求失败：${msg}` }, true)
  } finally { running.value = false }
}

watch(activeNav, (nav) => {
  if ((nav === 'cases' || nav === 'eval') && !docsLoaded.value) void refreshDocs()
})
onMounted(() => { void fetchPkulawStatus(props.token).catch(() => {}) })
</script>

<template>
  <div class="shell">
    <WorkspaceSidebar
      v-model:active-nav="activeNav" :nav-items="NAV_ITEMS" :selected-count="selectedDocIds.length"
      :threads="threads" :active-thread-id="activeThreadId"
      @create-thread="createThread" @switch-thread="switchThread" @delete-thread="deleteThread" @clear-threads="clearThreads"
    />
    <main class="main-panel">
      <template v-if="activeNav === 'hit'">
        <div class="toolbar">
          <select v-model="searchMode" class="sel">
            <option value="hybrid">双路融合 (Vector + BM25)</option>
            <option value="vector">仅向量召回</option>
            <option value="bm25">仅关键词召回</option>
          </select>
          <select v-model="answerStyle" class="sel" title="回答风格"><option value="standard">标准问答</option><option value="synthesis">全景归纳</option></select>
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
        <ChatThreadPanel :messages="activeThread.messages" :token="token" :case-slots="lastCaseSlots" @cite="citeSource" />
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
.ask-box { display: flex; flex-direction: column; gap: 8px; }
.main-panel { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 16px; display: flex; flex-direction: column; gap: 12px; min-height: 82vh; }
.toolbar, .src-head, .slots-bar { display: flex; align-items: center; justify-content: flex-start; gap: 6px; flex-wrap: wrap; }
.sel, .num { padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; } .num { width: 64px; }
.chk, .muted { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.ask-box textarea { width: 100%; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: inherit; font-size: 14px; }
.cite-src { border-top: 1px dashed var(--border); padding-top: 10px; } .src-head { margin-bottom: 8px; } .src-head strong { font-size: 13px; }
.err { margin: 0; color: var(--err); font-size: 12px; } @media (max-width: 900px) { .shell { grid-template-columns: 1fr; } }
</style>
