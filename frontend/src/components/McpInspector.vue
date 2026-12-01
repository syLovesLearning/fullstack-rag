<script setup lang="ts">
import { computed, ref } from 'vue'
import { fetchMcpData, postMcpRaw, type McpFetchResponse } from '../api/ragClient'
import { PKULAW_FIELD_ZH, PKULAW_PRESETS } from '../data/pkulawPresets'

const props = defineProps<{ token: string; defaultToken: string; configuredOnServer: boolean; onIngested: () => Promise<void> }>()
const emit = defineEmits<{ 'update:defaultToken': [val: string] }>()

const selectedKey = ref(PKULAW_PRESETS[0].key)
const endpointUrl = ref(PKULAW_PRESETS[0].url)
const toolName = ref(PKULAW_PRESETS[0].defaultTool)
const query = ref(PKULAW_PRESETS[0].sampleQuery)
const topK = ref(5)
const ingestToRag = ref(false)
const loading = ref(false)
const errMsg = ref('')
const result = ref<McpFetchResponse | null>(null)
const viewMode = ref<'parsed' | 'raw' | 'dict'>('parsed')
const showRawPost = ref(false)
const rawMethod = ref('tools/list')
const rawParamsText = ref('{}')
const rawSessionId = ref('')
const rawPostOut = ref<unknown>(null)

async function handleRawPost() {
  let parsedParams: Record<string, unknown> = {}
  try { parsedParams = JSON.parse(rawParamsText.value || '{}') } catch { errMsg.value = 'Params 不是合法 JSON'; return }
  loading.value = true; errMsg.value = ''
  try {
    const res = await postMcpRaw(props.token, { method: rawMethod.value.trim() || 'tools/list', params: parsedParams, endpoint_url: endpointUrl.value.trim() || undefined, pkulaw_token: props.defaultToken.trim() || undefined, session_id: rawSessionId.value.trim() || undefined })
    if (res.session_id) rawSessionId.value = res.session_id
    rawPostOut.value = res
    if (res.error) errMsg.value = res.error
  } catch (e) { errMsg.value = e instanceof Error ? e.message : 'POST 失败' } finally { loading.value = false }
}

const currentPreset = computed(() => PKULAW_PRESETS.find((p) => p.key === selectedKey.value) || PKULAW_PRESETS[0])

function onPresetChange() {
  const p = currentPreset.value
  endpointUrl.value = p.url
  toolName.value = p.defaultTool
  query.value = p.sampleQuery
}

function onTokenInput(evt: Event) {
  const val = (evt.target as HTMLInputElement).value
  emit('update:defaultToken', val)
}

async function handleFetch() {
  if (!query.value.trim() || loading.value) return
  loading.value = true
  errMsg.value = ''
  try {
    result.value = await fetchMcpData(props.token, {
      query: query.value.trim(),
      top_k: topK.value,
      endpoint_url: endpointUrl.value.trim() || undefined,
      tool_name: toolName.value.trim() || undefined,
      pkulaw_token: props.defaultToken.trim() || undefined,
      ingest_to_rag: ingestToRag.value,
    })
    if (result.value.error) errMsg.value = result.value.error
    if (result.value.ingested_doc_id) await props.onIngested()
  } catch (e) {
    errMsg.value = e instanceof Error ? e.message : '调用 MCP 失败'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="mcp-wrap">
    <div v-if="!configuredOnServer" class="token-bar">
      <span><strong>北大法宝 Token：</strong></span>
      <input
        :value="defaultToken"
        type="password"
        class="inp flex1"
        placeholder="在此粘贴 mcp.pkulaw.com 获取的 ACCESS_TOKEN（自动保存，也可写入 backend/.env）"
        @input="onTokenInput"
      />
    </div>

    <div class="form-grid">
      <select v-model="selectedKey" class="inp flex1" @change="onPresetChange">
        <option v-for="p in PKULAW_PRESETS" :key="p.key" :value="p.key">{{ p.label }}</option>
      </select>
      <input v-model="endpointUrl" class="inp flex2" placeholder="服务接口地址 (Endpoint URL)" />
    </div>

    <div class="hint-line">
      <span>说明：{{ currentPreset.desc }}</span>
      <span>参考工具名：<code>{{ currentPreset.defaultTool || '留空自动识别' }}</code>（指定 Tool 名输入框留空会自动调用该服务默认工具）</span>
    </div>

    <div class="form-grid">
      <input v-model="query" class="inp flex2" placeholder="输入检索关键词 / 法条 / 案由..." @keyup.enter="handleFetch" />
      <input v-model="toolName" class="inp flex1" placeholder="指定 Tool 名（建议留空自动识别）" />
      <label class="chk">返回条数 <input v-model.number="topK" type="number" min="5" max="20" class="inp num" /></label>
      <label class="chk"><input v-model="ingestToRag" type="checkbox" /> 写入本地 RAG</label>
      <button class="btn btn-primary" :disabled="!query.trim() || loading" @click="handleFetch">
        {{ loading ? '拉取中...' : '拉取 MCP 数据' }}
      </button>
      <button class="btn" @click="showRawPost = !showRawPost">{{ showRawPost ? '收起 POST 调试器' : '自定义 JSON-RPC POST' }}</button>
    </div>
    <div v-if="showRawPost" class="raw-post-box">
      <div class="form-grid">
        <input v-model="rawMethod" class="inp flex1" placeholder="method（如 initialize / tools/list / tools/call）" />
        <input v-model="rawSessionId" class="inp flex1" placeholder="Mcp-Session-Id（可选）" />
        <button class="btn btn-primary" :disabled="loading" @click="handleRawPost">发送 POST</button>
      </div>
      <textarea v-model="rawParamsText" rows="4" class="params-ta" placeholder='{"name":"search_law_articles","arguments":{"query_text":"劳动合同","size":5}}' />
      <pre v-if="rawPostOut" class="raw-box">{{ JSON.stringify(rawPostOut, null, 2) }}</pre>
    </div>

    <p v-if="errMsg" class="err">{{ errMsg }}</p>

    <template v-if="result">
      <div class="meta-bar">
        <span>实际调用工具：<code>{{ result.tool_name || '-' }}</code> · 服务端暴露工具：<code>{{ result.available_tools.join(', ') || '-' }}</code></span>
        <span v-if="result.ingested_doc_id" class="badge badge-ok">已写入本地库 ({{ result.ingested_doc_id.slice(0, 8) }})</span>
        <div class="switch-group">
          <button class="mini-btn" :class="{ active: viewMode === 'parsed' }" @click="viewMode = 'parsed'">解析文书/条目 ({{ result.items.length }})</button>
          <button class="mini-btn" :class="{ active: viewMode === 'raw' }" @click="viewMode = 'raw'">原始响应 JSON</button>
          <button class="mini-btn" :class="{ active: viewMode === 'dict' }" @click="viewMode = 'dict'">返回字段中文对照</button>
        </div>
      </div>

      <div v-if="viewMode === 'parsed'" class="list">
        <div v-if="!result.items.length" class="empty">暂无解析出的文书/条目，可切到「原始响应 JSON」查看报文结构</div>
        <div v-for="it in result.items" :key="it.rank" class="card">
          <div class="head"><strong>#{{ it.rank }} {{ it.title }}</strong><span class="badge badge-blue">{{ it.meta || 'MCP' }}</span></div>
          <p>{{ it.content }}</p>
        </div>
      </div>

      <pre v-else-if="viewMode === 'raw'" class="raw-box">{{ JSON.stringify({ arguments_used: result.arguments_used, raw_payload: result.raw_payload }, null, 2) }}</pre>

      <div v-else class="dict-grid">
        <div v-for="(zh, en) in PKULAW_FIELD_ZH" :key="en" class="dict-item">
          <code>{{ en }}</code><span>{{ zh }}</span>
        </div>
      </div>
    </template>
  </div>
</template>

<style scoped>
.mcp-wrap, .list { display: flex; flex-direction: column; gap: 10px; }
.form-grid, .meta-bar, .head, .switch-group, .token-bar, .hint-line { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.token-bar { background: #eff6ff; border: 1px solid #bfdbfe; padding: 8px 10px; border-radius: 8px; font-size: 12px; }
.hint-line { font-size: 12px; color: var(--muted); background: #f8fafc; padding: 6px 10px; border-radius: 6px; }
.inp { padding: 7px 10px; border: 1px solid var(--border); border-radius: 6px; font-size: 13px; }
.inp.num { width: 58px; } .flex1 { flex: 1; min-width: 160px; } .flex2 { flex: 2; min-width: 220px; }
.chk { font-size: 12px; color: var(--muted); display: flex; align-items: center; gap: 4px; }
.meta-bar { font-size: 12px; color: var(--muted); background: #f8fafc; padding: 8px 10px; border-radius: 8px; border: 1px solid var(--border); }
.mini-btn { border: 1px solid var(--border); background: #fff; padding: 4px 10px; border-radius: 6px; cursor: pointer; font-size: 12px; }
.mini-btn.active { background: var(--primary); color: #fff; border-color: var(--primary); }
.card { background: #f8fafc; border: 1px solid var(--border); border-radius: 8px; padding: 11px; }
.card p { margin: 6px 0 0; font-size: 13px; color: #334155; white-space: pre-wrap; line-height: 1.55; max-height: 260px; overflow-y: auto; }
.raw-box { background: #0f172a; color: #e2e8f0; padding: 12px; border-radius: 8px; font-size: 12px; line-height: 1.5; max-height: 62vh; overflow: auto; margin: 0; }
.dict-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 8px; }
.dict-item { display: flex; justify-content: space-between; padding: 8px 10px; background: #f8fafc; border: 1px solid var(--border); border-radius: 6px; font-size: 12px; }
.raw-post-box { display: flex; flex-direction: column; gap: 8px; background: #f8fafc; border: 1px solid #cbd5e1; border-radius: 8px; padding: 10px; }
.params-ta { width: 100%; padding: 8px; border: 1px solid var(--border); border-radius: 6px; font-family: monospace; font-size: 12px; }
.err { margin: 0; color: var(--err); font-size: 13px; } .empty { text-align: center; color: var(--muted); font-size: 13px; padding: 24px 0; }
</style>
