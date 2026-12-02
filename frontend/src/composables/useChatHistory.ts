// 多会话线程历史状态（006）：把旧版扁平历史升级为 ChatThread 线程模型，支持新建/切换/删除/迁移。
// 012c：可选 token 接入后端线程同步；无 token（含 Node 单测）时保持纯 localStorage 行为 100% 兼容。
import { computed, ref } from 'vue'
import type { CaseCard, PkulawHit, SourceChunk, TraceStep } from '../api/ragClient'
import {
  appendThreadMessageApi, createThreadApi, deleteThreadApi, listThreads, type ChatThreadDto,
} from '../api/chatClient.ts'

export interface ChatRecord {
  id: string
  createdAt: string
  mode: 'retrieve' | 'ask'
  question: string
  answer: string
  metaInfo: string
  elapsedMs: number
  rewrittenQuery: string | null
  refused: boolean
  mcpFallback: boolean
  traces: TraceStep[]
  sources: SourceChunk[]
  pkulawSources: PkulawHit[]
  caseCards?: CaseCard[]
  streaming?: boolean
  statusText?: string
  ttftMs?: number | null
}

export interface ChatThread {
  id: string
  title: string
  updatedAt: string
  messages: ChatRecord[]
}

const OLD_KEY = 'fullstack_rag_chat_history_v1'
const THREADS_KEY = 'fullstack_rag_threads_v1'
const MAX_THREADS = 10
const MAX_PER_THREAD = 20

function nowLabel(): string {
  return new Date().toLocaleTimeString('zh-CN', { hour12: false })
}

function parseThreads(raw: string | null): ChatThread[] | null {
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? (parsed as ChatThread[]) : null
  } catch {
    return null
  }
}

function loadInitial(): ChatThread[] {
  const current = parseThreads(localStorage.getItem(THREADS_KEY))
  if (current && current.length) return current.slice(0, MAX_THREADS)
  // 兼容迁移旧版扁平历史 → 单默认线程
  const oldRaw = localStorage.getItem(OLD_KEY)
  if (oldRaw) {
    try {
      const records = JSON.parse(oldRaw)
      if (Array.isArray(records)) {
        return [{
          id: `t_${Date.now()}`, title: '默认咨询会话', updatedAt: nowLabel(),
          messages: records.slice(0, MAX_PER_THREAD),
        }]
      }
    } catch { /* 忽略损坏的旧数据，回落默认线程 */ }
  }
  return [{ id: `t_${Date.now()}`, title: '默认咨询会话', updatedAt: nowLabel(), messages: [] }]
}

function threadFromDto(dto: ChatThreadDto): ChatThread {
  return {
    id: dto.id, title: dto.title, updatedAt: dto.updated_at,
    messages: (dto.messages || []).map((m) => ({
      id: m.id, createdAt: m.created_at,
      mode: (m.mode === 'retrieve' ? 'retrieve' : 'ask') as ChatRecord['mode'],
      question: m.question, answer: m.answer, metaInfo: m.meta_info, elapsedMs: m.elapsed_ms,
      rewrittenQuery: m.rewritten_query ?? null, refused: Boolean(m.refused), mcpFallback: Boolean(m.mcp_fallback),
      traces: (m.traces || []) as TraceStep[], sources: (m.sources || []) as SourceChunk[],
      pkulawSources: (m.pkulaw_sources || []) as PkulawHit[], ttftMs: m.ttft_ms ?? null,
    })),
  }
}

export function useChatHistory(token?: string) {
  const threads = ref<ChatThread[]>(loadInitial())
  const activeThreadId = ref<string>(threads.value[0]?.id ?? '')
  const activeThread = computed<ChatThread>(() =>
    threads.value.find((t) => t.id === activeThreadId.value) ?? threads.value[0],
  )
  // 本地乐观线程 id → 服务端真实 id 的映射（未同步完成前消息写入沿用本地 id）
  const serverIds = new Map<string, string>()
  const serverIdOf = (threadId: string) => serverIds.get(threadId) || threadId

  function persist() {
    try {
      localStorage.setItem(THREADS_KEY, JSON.stringify(threads.value.slice(0, MAX_THREADS)))
    } catch { /* ignore quota */ }
  }

  if (token) {
    void listThreads(token).then((dtos) => {
      if (!dtos.length) return
      const remote = dtos.map(threadFromDto)
      const localOnly = threads.value.filter((t) => t.messages.length && !remote.some((r) => r.id === t.id))
      threads.value = [...remote, ...localOnly].slice(0, MAX_THREADS)
      activeThreadId.value = threads.value[0]?.id ?? ''
      persist()
    }).catch(() => { /* 网络失败静默保留本地缓存 */ })
  }

  function addRecord(entry: Omit<ChatRecord, 'id' | 'createdAt'>): ChatRecord {
    const compactSources = entry.sources.slice(0, 10).map((s) => ({ ...s, content: s.content.slice(0, 600) }))
    const rec: ChatRecord = {
      ...entry, sources: compactSources,
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      createdAt: nowLabel(),
    }
    const t = activeThread.value
    if (!t) return rec
    const untitled = t.title === '新会话' || t.title === '默认咨询会话'
    t.messages = [rec, ...t.messages].slice(0, MAX_PER_THREAD)
    if (untitled && rec.question) t.title = rec.question.slice(0, 24)
    t.updatedAt = rec.createdAt
    persist()
    return t.messages[0]
  }

  function patchRecord(id: string, updater: (m: ChatRecord) => void, save = false) {
    const thread = activeThread.value
    const target = thread?.messages.find((m) => m.id === id)
    if (!target) return
    updater(target)
    if (!save) return
    persist()
    if (token && !target.streaming) {
      // 消息完成（非流式）时异步同步后端；失败静默降级
      void appendThreadMessageApi(token, serverIdOf(thread!.id), {
        mode: target.mode, question: target.question, answer: target.answer, meta_info: target.metaInfo,
        elapsed_ms: target.elapsedMs, ttft_ms: target.ttftMs ?? null, rewritten_query: target.rewrittenQuery,
        refused: target.refused, mcp_fallback: target.mcpFallback,
        traces: target.traces, sources: target.sources, pkulaw_sources: target.pkulawSources,
      }).catch(() => { /* 静默降级 */ })
    }
  }

  function createThread(): ChatThread {
    const t: ChatThread = {
      id: `t_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      title: '新会话', updatedAt: nowLabel(), messages: [],
    }
    threads.value = [t, ...threads.value].slice(0, MAX_THREADS)
    activeThreadId.value = t.id
    persist()
    if (token) {
      void createThreadApi(token).then((dto) => serverIds.set(t.id, dto.id)).catch(() => { /* 静默降级 */ })
    }
    return t
  }

  function switchThread(id: string) { activeThreadId.value = id }

  function deleteThread(id: string) {
    if (token) void deleteThreadApi(token, serverIdOf(id)).catch(() => { /* 静默降级 */ })
    threads.value = threads.value.filter((t) => t.id !== id)
    if (!threads.value.length) {
      // 删除到空时自动补回默认会话，保证 activeThread 恒有效
      threads.value = [{ id: `t_${Date.now()}`, title: '默认咨询会话', updatedAt: nowLabel(), messages: [] }]
    }
    if (activeThreadId.value === id) activeThreadId.value = threads.value[0].id
    persist()
  }

  function clearThreads() {
    threads.value = [{ id: `t_${Date.now()}`, title: '默认咨询会话', updatedAt: nowLabel(), messages: [] }]
    activeThreadId.value = threads.value[0].id
    localStorage.removeItem(THREADS_KEY)
    localStorage.removeItem(OLD_KEY)
  }

  // 仅提取当前活跃线程最近 3 轮（最多 6 条），杜绝跨话题上下文串味
  function buildHistoryPayload(): { role: string; content: string }[] {
    const recent = activeThread.value?.messages.slice(0, 3).reverse() ?? []
    const msgs: { role: string; content: string }[] = []
    for (const r of recent) {
      msgs.push({ role: 'user', content: r.question })
      if (r.answer) msgs.push({ role: 'assistant', content: r.answer.slice(0, 400) })
    }
    return msgs.slice(-6)
  }

  return {
    threads, activeThreadId, activeThread, addRecord, patchRecord,
    buildHistoryPayload, createThread, switchThread, deleteThread, clearThreads,
  }
}
