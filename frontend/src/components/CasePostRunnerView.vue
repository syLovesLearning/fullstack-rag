<script setup lang="ts">
import { ref } from 'vue'
import { postMcpRaw, type PkulawHit } from '../api/ragClient'

const props = defineProps<{ token: string; pkulawToken: string; configuredOnServer: boolean; onIngested: () => Promise<void> }>()
const emit = defineEmits<{ 'update:pkulawToken': [val: string] }>()

const endpointUrl = ref('https://apim-gateway.pkulaw.com/mcp-case')
const fulltext = ref('解除劳动合同 经济补偿金')
const fulltextMatch = ref<'fuzzy' | 'exact'>('fuzzy')
const titleKw = ref('')
const categoryStr = ref('')
const pageSize = ref(5)
const sortBy = ref<'relevance' | 'last_instance_date_desc' | 'last_instance_date_asc'>('relevance')
const ingestToRag = ref(false)
const sessionId = ref('')
const showJson = ref(false)
const tab = ref<'cards' | 'raw'>('cards')

const paramsJson = ref('')
const sending = ref(false)
const errMsg = ref('')
const statusMsg = ref('')
const items = ref<PkulawHit[]>([])
const rawResponse = ref<unknown>(null)

function buildParamsFromForm() {
  const args: Record<string, unknown> = {
    fulltext: fulltext.value.trim(),
    fulltext_match: fulltextMatch.value,
    page_size: pageSize.value,
    sort: sortBy.value,
  }
  if (titleKw.value.trim()) args.title = titleKw.value.trim()
  const cats = categoryStr.value.split(/[,，]/).map((s) => s.trim()).filter(Boolean).slice(0, 5)
  if (cats.length) args.category = cats
  return { name: 'search_cases_by_keyword', arguments: args }
}

function syncJsonFromForm() {
  paramsJson.value = JSON.stringify(buildParamsFromForm(), null, 2)
}
syncJsonFromForm()

async function runCasePost() {
  if (sending.value) return
  errMsg.value = ''
  statusMsg.value = ''
  let parsedParams: Record<string, unknown>
  if (showJson.value) {
    try { parsedParams = JSON.parse(paramsJson.value || '{}') }
    catch { errMsg.value = 'JSON 格式不合法，请检查后重试'; return }
  } else {
    parsedParams = buildParamsFromForm()
    syncJsonFromForm()
  }

  sending.value = true
  try {
    const res = await postMcpRaw(props.token, {
      method: 'tools/call',
      params: parsedParams,
      endpoint_url: endpointUrl.value.trim(),
      pkulaw_token: props.pkulawToken.trim() || undefined,
      session_id: sessionId.value.trim() || undefined,
      ingest_to_rag: ingestToRag.value,
      doc_title: `案例_${fulltext.value.trim().slice(0, 16) || 'pkulaw'}`,
    })
    if (res.session_id) sessionId.value = res.session_id
    rawResponse.value = res.data
    items.value = res.items || []
    if (res.error) errMsg.value = res.error
    else statusMsg.value = `请求成功 · 解析到 ${items.value.length} 条案例`
    if (res.ingested_doc_id) {
      statusMsg.value += ' · 已写入左侧本地知识库建索引'
      await props.onIngested()
    }
  } catch (e) {
    errMsg.value = e instanceof Error ? e.message : '请求失败'
  } finally {
    sending.value = false
  }
}
</script>

<template>
  <div class="case-wrap">
    <div class="head-bar">
      <div>
        <h3>司法案例关键词检索 (<code>search_cases_by_keyword</code>)</h3>
        <p class="sub">完全对齐 Postman 跑通的 <code>/mcp-case</code> 协议，支持浏览器可视化检索、看原始 JSON 与一键入库</p>
      </div>
      <div class="ops">
        <button class="btn" @click="showJson = !showJson; if (showJson) syncJsonFromForm()">
          {{ showJson ? '切换表单模式' : '查看/编辑请求 JSON' }}
        </button>
        <button class="btn btn-primary" :disabled="sending" @click="runCasePost">
          {{ sending ? '检索中...' : '执行案例检索' }}
        </button>
      </div>
    </div>

    <div v-if="!configuredOnServer" class="tok-box">
      <span><strong>北大法宝 Token：</strong></span>
      <input
        :value="pkulawToken" type="password" class="inp flex1"
        placeholder="粘贴 mcp.pkulaw.com 获取的 ACCESS_TOKEN（自动保存）"
        @input="emit('update:pkulawToken', ($event.target as HTMLInputElement).value)"
      />
    </div>

    <div class="form-row">
      <input v-model="fulltext" class="inp flex2" placeholder="正文关键词 fulltext（空格=且，|=或，如：解除劳动合同 经济补偿金）" @keyup.enter="runCasePost" />
      <select v-model="fulltextMatch" class="inp">
        <option value="fuzzy">匹配：fuzzy（宽泛）</option>
        <option value="exact">匹配：exact（原文连续）</option>
      </select>
      <select v-model="sortBy" class="inp">
        <option value="relevance">排序：相关度</option>
        <option value="last_instance_date_desc">排序：最新审结</option>
        <option value="last_instance_date_asc">排序：最早审结</option>
      </select>
      <label class="chk">条数 <input v-model.number="pageSize" type="number" min="1" max="50" class="inp num" /></label>
    </div>

    <div class="form-row">
      <input v-model="titleKw" class="inp flex1" placeholder="标题关键词 title（可选，如：劳动合同纠纷）" />
      <input v-model="categoryStr" class="inp flex1" placeholder="案由 category（可选，逗号分隔，如：劳动争议）" />
      <label class="chk"><input v-model="ingestToRag" type="checkbox" /> 抓取结果写入本地 RAG 建索引</label>
    </div>

    <textarea v-if="showJson" v-model="paramsJson" rows="9" class="json-ed" spellcheck="false" />

    <p v-if="errMsg" class="err">{{ errMsg }}</p>

    <template v-if="rawResponse">
      <div class="meta-bar">
        <span class="badge badge-ok" v-if="statusMsg">{{ statusMsg }}</span>
        <span v-else class="muted">已收到响应</span>
        <div class="ops">
          <button class="mini-btn" :class="{ active: tab === 'cards' }" @click="tab = 'cards'">解析案例卡片 ({{ items.length }})</button>
          <button class="mini-btn" :class="{ active: tab === 'raw' }" @click="tab = 'raw'">原始响应 JSON</button>
        </div>
      </div>

      <div v-if="tab === 'cards'" class="list">
        <div v-if="!items.length" class="empty">暂无解析出的案例卡片，请切到「原始响应 JSON」查看数据结构</div>
        <div v-for="it in items" :key="it.rank" class="card">
          <div class="c-head"><strong>#{{ it.rank }} {{ it.title }}</strong><span v-if="it.meta" class="badge badge-blue">{{ it.meta }}</span></div>
          <p>{{ it.content }}</p>
        </div>
      </div>

      <pre v-else class="raw-pre">{{ JSON.stringify(rawResponse, null, 2) }}</pre>
    </template>
  </div>
</template>

<style scoped>
.case-wrap, .list { display: flex; flex-direction: column; gap: 10px; }
.head-bar, .form-row, .tok-box, .meta-bar, .ops, .c-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.head-bar h3 { margin: 0; font-size: 16px; } .sub { margin: 2px 0 0; font-size: 12px; color: var(--muted); }
.tok-box { background: #eff6ff; border: 1px solid #bfdbfe; padding: 8px 10px; border-radius: 8px; font-size: 12px; }
.inp { padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.inp.num { width: 58px; } .flex1 { flex: 1; min-width: 160px; } .flex2 { flex: 2; min-width: 240px; }
.chk { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.json-ed { width: 100%; padding: 10px; border: 1px solid #cbd5e1; border-radius: 8px; font-family: Consolas, monospace; font-size: 12px; }
.meta-bar { background: #f8fafc; border: 1px solid var(--border); padding: 8px 10px; border-radius: 8px; font-size: 12px; }
.mini-btn { border: 1px solid var(--border); background: #fff; padding: 4px 10px; border-radius: 6px; cursor: pointer; font-size: 12px; }
.mini-btn.active { background: var(--primary); color: #fff; border-color: var(--primary); }
.card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 11px; }
.card p { margin: 6px 0 0; font-size: 13px; color: #334155; white-space: pre-wrap; line-height: 1.55; max-height: 260px; overflow-y: auto; }
.raw-pre { margin: 0; padding: 12px; background: #0f172a; color: #e2e8f0; border-radius: 8px; font-size: 12px; line-height: 1.5; max-height: 58vh; overflow: auto; }
.err { margin: 0; color: var(--err); font-size: 13px; } .empty { text-align: center; color: var(--muted); font-size: 13px; padding: 24px 0; }
</style>
