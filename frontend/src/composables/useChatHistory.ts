// 多会话线程历史状态（006）：把旧版扁平历史升级为 ChatThread 线程模型，支持新建/切换/删除/迁移。
import { computed, ref } from 'vue'
import type { PkulawHit, SourceChunk, TraceStep } from '../api/ragClient'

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

export function useChatHistory() {
  const threads = ref<ChatThread[]>(loadInitial())
  const activeThreadId = ref<string>(threads.value[0]?.id ?? '')
  const activeThread = computed<ChatThread>(() =>
    threads.value.find((t) => t.id === activeThreadId.value) ?? threads.value[0],
  )

  function persist() {
    try {
      localStorage.setItem(THREADS_KEY, JSON.stringify(threads.value.slice(0, MAX_THREADS)))
    } catch { /* ignore quota */ }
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
    const target = activeThread.value?.messages.find((m) => m.id === id)
    if (!target) return
    updater(target)
    if (save) persist()
  }

  function createThread(): ChatThread {
    const t: ChatThread = {
      id: `t_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      title: '新会话', updatedAt: nowLabel(), messages: [],
    }
    threads.value = [t, ...threads.value].slice(0, MAX_THREADS)
    activeThreadId.value = t.id
    persist()
    return t
  }

  function switchThread(id: string) { activeThreadId.value = id }

  function deleteThread(id: string) {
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