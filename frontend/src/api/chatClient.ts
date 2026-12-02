// 012c 会话线程后端同步客户端：封装 /api/v1/rag/threads 4 个接口。
import { apiRequest } from './client.ts'

export interface ChatMessageDto {
  id: string
  thread_id: string
  mode: string
  question: string
  answer: string
  meta_info: string
  elapsed_ms: number
  ttft_ms?: number | null
  rewritten_query?: string | null
  refused: boolean
  mcp_fallback: boolean
  traces: unknown[]
  sources: unknown[]
  pkulaw_sources: unknown[]
  created_at: string
}

export interface ChatThreadDto {
  id: string
  user_id: string
  title: string
  created_at: string
  updated_at: string
  messages: ChatMessageDto[]
}

export const listThreads = (token: string) =>
  apiRequest<ChatThreadDto[]>('/api/v1/rag/threads', { token })

export const createThreadApi = (token: string, title = '新会话') =>
  apiRequest<ChatThreadDto>('/api/v1/rag/threads', { method: 'POST', token, body: { title } })

export const appendThreadMessageApi = (token: string, threadId: string, body: Record<string, unknown>) =>
  apiRequest<ChatMessageDto>(`/api/v1/rag/threads/${threadId}/messages`, { method: 'POST', token, body })

export const deleteThreadApi = (token: string, threadId: string) =>
  apiRequest<{ deleted: boolean }>(`/api/v1/rag/threads/${threadId}`, { method: 'DELETE', token })
