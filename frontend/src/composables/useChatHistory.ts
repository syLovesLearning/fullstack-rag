import { ref } from 'vue'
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
}

const STORAGE_KEY = 'fullstack_rag_chat_history_v1'
const MAX_RECORDS = 20

function loadInitial(): ChatRecord[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.slice(0, MAX_RECORDS) : []
  } catch {
    return []
  }
}

export function useChatHistory() {
  const records = ref<ChatRecord[]>(loadInitial())

  function persist() {
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(records.value.slice(0, MAX_RECORDS)))
    } catch {
      records.value = records.value.slice(0, 8)
      try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(records.value))
      } catch { /* ignore quota error */ }
    }
  }

  function addRecord(entry: Omit<ChatRecord, 'id' | 'createdAt'>): ChatRecord {
    const compactSources = entry.sources.slice(0, 10).map((s) => ({ ...s, content: s.content.slice(0, 600) }))
    const rec: ChatRecord = {
      ...entry,
      sources: compactSources,
      id: `${Date.now()}_${Math.random().toString(36).slice(2, 7)}`,
      createdAt: new Date().toLocaleTimeString('zh-CN', { hour12: false }),
    }
    records.value = [rec, ...records.value].slice(0, MAX_RECORDS)
    persist()
    return rec
  }

  function buildHistoryPayload(): { role: string; content: string }[] {
    const recent = records.value.slice(0, 3).reverse()
    const msgs: { role: string; content: string }[] = []
    for (const r of recent) {
      msgs.push({ role: 'user', content: r.question })
      if (r.answer) msgs.push({ role: 'assistant', content: r.answer.slice(0, 400) })
    }
    return msgs.slice(-6)
  }

  function removeRecord(id: string) {
    records.value = records.value.filter((r) => r.id !== id)
    persist()
  }

  function clearHistory() {
    records.value = []
    localStorage.removeItem(STORAGE_KEY)
  }

  return { records, addRecord, buildHistoryPayload, removeRecord, clearHistory }
}
