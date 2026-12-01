<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue'
import {
  askQuestion, deleteDocument, fetchPkulawStatus, listDocuments, retrieveChunks, uploadDocument,
  type PkulawHit, type RagDocument, type SourceChunk, type TraceStep,
} from '../api/ragClient'
import CaseTableView from '../components/CaseTableView.vue'
import ChunkInspector from '../components/ChunkInspector.vue'
import EvalManager from '../components/EvalManager.vue'
import LawCaseGraphView from '../components/LawCaseGraphView.vue'
import RetrievalComparePanel from '../components/RetrievalComparePanel.vue'
import TracePanel from '../components/TracePanel.vue'

const props = defineProps<{ token: string }>()
type NavKey = 'hit' | 'cases' | 'graph' | 'chunks' | 'eval'
const NAV_ITEMS: { key: NavKey; title: string; desc: string }[] = [
  { key: 'hit', title: '双路问答 & Trace', desc: 'Vector + BM25 + 溯源' },
  { key: 'cases', title: '案例台账总览', desc: '诉求 / 结果 / 胜败筛选' },
  { key: 'graph', title: '法条→案例图谱', desc: '实体法条关联与裁判下钻' },
  { key: 'chunks', title: '切片检视器', desc: '检查结构化分块质量' },
  { key: 'eval', title: '测试集与评测门禁', desc: '命中率回归基线' },
]
const FAVOR_LABEL: Record<string, string> = { employee: '偏劳动者', employer: '偏单位', partial: '部分支持' }

const activeNav = ref<NavKey>('hit')
const docs = ref<RagDocument[]>([])
const selectedDocIds = ref<string[]>([])
const inspectedDoc = ref<RagDocument | null>(null)
const uploading = ref(false)
const uploadErr = ref('')
const question = ref('')
const searchMode = ref<'hybrid' | 'vector' | 'bm25'>('hybrid')
const topK = ref(5)
const lawBoostWeight = ref(0.35)
const enablePkulaw = ref(false)
const pkulawToken = ref(localStorage.getItem('pkulaw_mcp_token') || '')
const running = ref(false)
const answer = ref('')
const metaInfo = ref('')
const traces = ref<TraceStep[]>([])
const sources = ref<SourceChunk[]>([])
const pkulawSources = ref<PkulawHit[]>([])
const errMsg = ref('')
let pollTimer: number | null = null

const hasRunningTask = computed(() => docs.value.some((d) => d.status === 'PENDING' || d.status === 'PROCESSING'))

async function refreshDocs() {
  try { docs.value = await listDocuments(props.token) } catch (e) { uploadErr.value = e instanceof Error ? e.message : '加载失败' }
}

async function onFileChange(evt: Event) {
  const input = evt.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  uploading.value = true; uploadErr.value = ''
  try { await uploadDocument(props.token, file); await refreshDocs() }
  catch (e) { uploadErr.value = e instanceof Error ? e.message : '上传失败' }
  finally { uploading.value = false; input.value = '' }
}

async function handleDelete(docId: string) {
  await deleteDocument(props.token, docId)
  selectedDocIds.value = selectedDocIds.value.filter((id) => id !== docId)
  if (inspectedDoc.value?.id === docId) inspectedDoc.value = null
  await refreshDocs()
}

function inspectDoc(doc: RagDocument) { inspectedDoc.value = doc; activeNav.value = 'chunks' }
function jumpToAsk(prompt: string) { question.value = prompt; activeNav.value = 'hit' }

async function runQuery(mode: 'retrieve' | 'ask') {
  const q = question.value.trim()
  if (!q || running.value) return
  running.value = true; errMsg.value = ''
  try {
    const payload = {
      question: q, top_k: topK.value, search_mode: searchMode.value,
      doc_ids: selectedDocIds.value.length ? selectedDocIds.value : undefined,
      law_boost_weight: lawBoostWeight.value,
      enable_pkulaw: enablePkulaw.value, pkulaw_token: pkulawToken.value.trim() || undefined,
    }
    const res = mode === 'retrieve' ? await retrieveChunks(props.token, payload) : await askQuestion(props.token, payload)
    answer.value = 'answer' in res ? res.answer : ''
    metaInfo.value = `模式: ${res.search_mode} · Provider: ${res.provider} · 总耗时 ${res.elapsed_ms} ms`
    traces.value = res.traces; sources.value = res.sources; pkulawSources.value = res.pkulaw_sources || []
  } catch (e) { errMsg.value = e instanceof Error ? e.message : '请求失败' }
  finally { running.value = false }
}

onMounted(async () => {
  await refreshDocs()
  try { await fetchPkulawStatus(props.token) } catch { /* ignore */ }
  pollTimer = window.setInterval(() => { if (hasRunningTask.value) void refreshDocs() }, 2000)
})
onUnmounted(() => { if (pollTimer !== null) clearInterval(pollTimer) })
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
      <div class="kb-box">
        <div class="kb-head">
          <strong>本地知识库 ({{ docs.length }})</strong>
          <label class="btn btn-primary mini">+ 上传
            <input type="file" accept=".pdf,.docx,.doc,.txt,.md,.csv,.json,.log,.py,.ts" hidden :disabled="uploading" @change="onFileChange" />
          </label>
        </div>
        <p v-if="uploadErr" class="err small">{{ uploadErr }}</p>
        <div class="doc-list">
          <div v-if="!docs.length" class="empty">支持清洗后的 MD / PDF / Word</div>
          <div v-for="doc in docs" :key="doc.id" class="doc-item">
            <label class="doc-title">
              <input v-model="selectedDocIds" type="checkbox" :value="doc.id" :disabled="doc.status !== 'READY'" />
              <span :title="doc.file_name">{{ doc.file_name }}</span>
            </label>
            <div class="doc-foot">
              <span class="badge" :class="doc.status === 'READY' ? 'badge-ok' : doc.status === 'FAILED' ? 'badge-err' : 'badge-blue'">
                {{ doc.status === 'PROCESSING' ? `${doc.processed_chunks}/${doc.total_chunks}` : `${doc.total_chunks}块` }}
              </span>
              <span v-if="FAVOR_LABEL[doc.favor_party]" class="badge badge-favor" :title="doc.favor_reason">{{ FAVOR_LABEL[doc.favor_party] }}</span>
              <div class="ops">
                <button v-if="doc.status === 'READY'" class="link-btn" @click="inspectDoc(doc)">切片</button>
                <button class="del-btn" @click="handleDelete(doc.id)">删</button>
              </div>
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
          <label class="chk" title="法条命中后沿条号关联判例的加权系数">法条→案例权重 <input v-model.number="lawBoostWeight" type="number" min="0" max="2" step="0.05" class="num" /></label>
          <label class="chk"><input v-model="enablePkulaw" type="checkbox" /> 北大法宝对照</label>
        </div>
        <div class="ask-box">
          <textarea v-model="question" rows="2" placeholder="输入检索词或问题（Ctrl+Enter 召回）..." @keydown.ctrl.enter="runQuery('retrieve')" />
          <div class="toolbar">
            <button class="btn btn-primary" :disabled="!question.trim() || running" @click="runQuery('retrieve')">双路召回 &amp; Trace</button>
            <button class="btn" :disabled="!question.trim() || running" @click="runQuery('ask')">RAG 问答</button>
            <span v-if="metaInfo" class="muted">{{ metaInfo }}</span>
          </div>
        </div>
        <p v-if="errMsg" class="err">{{ errMsg }}</p>
        <TracePanel :traces="traces" />
        <section v-if="answer" class="ans-card"><h3>回答</h3><div class="ans-text">{{ answer }}</div></section>
        <RetrievalComparePanel :sources="sources" :pkulaw-sources="pkulawSources" :enable-pkulaw="enablePkulaw" />
      </template>
      <CaseTableView v-else-if="activeNav === 'cases'" :token="token" :docs="docs" :on-refresh="refreshDocs" :on-inspect="inspectDoc" />
      <LawCaseGraphView v-else-if="activeNav === 'graph'" :token="token" @ask-law="jumpToAsk" />
      <ChunkInspector v-else-if="activeNav === 'chunks'" :token="token" :doc="inspectedDoc" />
      <EvalManager v-else :token="token" :docs="docs" :search-mode="searchMode" :top-k="topK" />
    </main>
  </div>
</template>

<style scoped>
.shell { display: grid; grid-template-columns: 260px 1fr; gap: 14px; padding: 14px; max-width: 1600px; margin: 0 auto; align-items: start; }
.sidebar, .nav-menu, .kb-box, .doc-list, .ask-box { display: flex; flex-direction: column; gap: 8px; }
.nav-menu, .kb-box, .main-panel { background: var(--card); border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
.main-panel { padding: 16px; display: flex; flex-direction: column; gap: 12px; min-height: 82vh; }
.nav-btn { text-align: left; border: 1px solid transparent; background: transparent; padding: 9px 10px; border-radius: 8px; cursor: pointer; display: flex; flex-direction: column; gap: 2px; }
.nav-btn:hover { background: #f8fafc; } .nav-btn.active { background: var(--primary-soft); border-color: #bfdbfe; }
.nav-t { font-size: 13px; font-weight: 600; color: var(--text); } .nav-btn.active .nav-t { color: var(--primary); }
.nav-d, .muted { font-size: 11px; color: var(--muted); }
.kb-head, .doc-foot, .toolbar, .ops { display: flex; align-items: center; justify-content: space-between; gap: 6px; flex-wrap: wrap; }
.toolbar { justify-content: flex-start; } .btn.mini { padding: 4px 8px; font-size: 12px; }
.doc-list { max-height: 44vh; overflow-y: auto; } .doc-item { border: 1px solid var(--border); border-radius: 8px; padding: 7px 8px; display: flex; flex-direction: column; gap: 4px; }
.doc-title { display: flex; align-items: center; gap: 5px; font-size: 12px; font-weight: 500; overflow: hidden; }
.doc-title span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 185px; }
.badge-favor { background: #fef3c7; color: #92400e; }
.link-btn, .del-btn { border: none; background: transparent; cursor: pointer; font-size: 11px; padding: 0 2px; } .link-btn { color: var(--primary); } .del-btn { color: var(--err); }
.sel, .num { padding: 5px 8px; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; } .num { width: 50px; }
.chk { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.ask-box textarea { width: 100%; padding: 10px; border: 1px solid var(--border); border-radius: 8px; font-family: inherit; font-size: 14px; }
.ans-card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 12px; } .ans-card h3 { margin: 0 0 6px; font-size: 14px; }
.ans-text { font-size: 13px; white-space: pre-wrap; line-height: 1.6; } .err { margin: 0; color: var(--err); font-size: 12px; } .empty { text-align: center; color: var(--muted); font-size: 12px; padding: 12px 0; }
@media (max-width: 900px) { .shell { grid-template-columns: 1fr; } }
</style>
