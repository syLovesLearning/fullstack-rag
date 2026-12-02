<script setup lang="ts">
import { ref } from 'vue'
import type { ChatRecord } from '../composables/useChatHistory'
import { renderRichText } from '../utils/richCitation'
import CaseCardsPanel from './CaseCardsPanel.vue'
import CompensationCard from './CompensationCard.vue'
import TracePanel from './TracePanel.vue'

defineProps<{ messages: ChatRecord[]; token?: string; caseSlots?: Record<string, string> }>()
const emit = defineEmits<{ (e: 'cite', idx: number, msg: ChatRecord): void }>()

const expandedTrace = ref<Record<string, boolean>>({})

function toggleTrace(id: string) {
  expandedTrace.value[id] = !expandedTrace.value[id]
}

// fix-001：紧凑时间线（改写 → 检索合计 → 首字延迟 → 总耗时）
function timeline(msg: ChatRecord): string {
  const parts: string[] = []
  const rewrite = msg.traces.find((t) => t.step === '0_query_rewrite')
  if (rewrite) parts.push(`改写 ${rewrite.elapsed_ms}ms`)
  const recall = msg.traces.filter((t) => /^[1-5]/.test(t.step)).reduce((a, t) => a + (t.elapsed_ms || 0), 0)
  if (recall) parts.push(`检索 ${recall}ms`)
  if (msg.ttftMs != null) parts.push(`首字 ${msg.ttftMs}ms`)
  parts.push(`总计 ${msg.elapsedMs}ms`)
  return parts.join(' · ')
}

// v-html 输出的 .cite-pill 无法绑 Vue 事件，用事件委托捕获角标点击
function onCiteClick(e: Event, msg: ChatRecord) {
  const el = (e.target as HTMLElement).closest('.cite-pill') as HTMLElement | null
  const idx = el?.dataset.idx
  if (idx) emit('cite', Number(idx), msg)
}
</script>

<template>
  <div class="thread-panel">
    <div v-if="!messages.length" class="empty">当前会话暂无对话，输入问题开始咨询</div>
    <div v-for="msg in messages" :key="msg.id" class="turn">
      <div class="bubble user">
        <span class="role">你</span>
        <div class="q-text">{{ msg.question }}</div>
        <span class="meta">{{ msg.mode === 'ask' ? '问答' : '召回' }} · {{ msg.elapsedMs }}ms · {{ msg.createdAt }}</span>
      </div>
      <div class="bubble assistant">
        <span class="role">助手 <em v-if="msg.streaming && msg.answer" class="live-tag">流式生成中…</em></span>
        <div v-if="msg.streaming && !msg.answer" class="stream-wait">
          <span class="spinner"></span>
          <span>{{ msg.statusText || '正在检索知识库并准备回答...' }}</span>
        </div>
        <div v-if="msg.answer" class="rich" v-html="renderRichText(msg.answer)" @click="onCiteClick($event, msg)"></div>
        <div v-if="msg.statusText && msg.answer && msg.streaming" class="stream-sub">{{ msg.statusText }}</div>
        <div v-if="!msg.streaming && (msg.traces.length || msg.ttftMs != null)" class="timeline">{{ timeline(msg) }}</div>
        <TracePanel
          v-if="expandedTrace[msg.id]"
          :traces="msg.traces"
          :total-elapsed-ms="msg.elapsedMs"
          :rewritten-query="msg.rewrittenQuery"
          :refused="msg.refused"
          :mcp-fallback="msg.mcpFallback"
        />
        <CaseCardsPanel v-if="msg.caseCards?.length" :cards="msg.caseCards" />
        <button class="trace-toggle" type="button" @click="toggleTrace(msg.id)">
          {{ expandedTrace[msg.id] ? '收起本轮 Trace' : '查看本轮 Trace' }}
        </button>
      </div>
    </div>
    <CompensationCard v-if="token && messages.length" :token="token" :slots="caseSlots" />
  </div>
</template>

<style scoped>
.thread-panel { display: flex; flex-direction: column; gap: 14px; }
.turn { display: flex; flex-direction: column; gap: 6px; }
.bubble { border: 1px solid var(--border); border-radius: 10px; padding: 10px 12px; }
.bubble.user { background: var(--primary-soft); border-color: #bfdbfe; }
.bubble.assistant { background: #f8fafc; }
.role { font-size: 11px; font-weight: 700; color: var(--primary); display: block; margin-bottom: 4px; }
.q-text { font-size: 13px; line-height: 1.5; white-space: pre-wrap; }
.meta { font-size: 10px; color: var(--muted); display: block; margin-top: 6px; }
.rich { font-size: 13px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: break-word; }
:deep(.cite-pill) { border: 1px solid #bfdbfe; background: #eff6ff; color: var(--primary); border-radius: 6px; font-size: 11px; padding: 0 6px; margin: 0 2px; cursor: pointer; }
:deep(.md-h) { display: block; font-size: 14px; margin: 4px 0; color: var(--text); }
:deep(.md-ul) { margin-left: 18px; list-style: disc; }
:deep(.md-ol) { margin-left: 18px; list-style: decimal; }
.trace-toggle { border: 1px dashed var(--border); background: transparent; color: var(--muted); border-radius: 6px; font-size: 11px; padding: 3px 8px; cursor: pointer; align-self: flex-start; margin-top: 8px; }
.empty { text-align: center; color: var(--muted); font-size: 13px; padding: 24px 12px; border: 1px dashed var(--border); border-radius: 8px; }
.stream-wait { display: flex; align-items: center; gap: 8px; font-size: 13px; color: var(--primary); padding: 4px 0; }
.spinner { width: 14px; height: 14px; border: 2px solid #bfdbfe; border-top-color: var(--primary); border-radius: 50%; animation: spin 0.8s linear infinite; flex-shrink: 0; }
.live-tag { font-style: normal; font-weight: 500; font-size: 10px; background: #dbeafe; color: var(--primary); padding: 1px 6px; border-radius: 999px; margin-left: 6px; }
.stream-sub { font-size: 11px; color: var(--muted); margin-top: 4px; }
.timeline { font-size: 10px; color: var(--muted); margin-top: 8px; letter-spacing: 0.2px; }
@keyframes spin { to { transform: rotate(360deg); } }
</style>
