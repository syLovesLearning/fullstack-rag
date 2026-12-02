// 008 SSE 流式问答客户端：先秒收 retrieval 帧，再逐字接收 delta 增量并更新 Trace。
import { apiUrl } from './client'
import type { RetrieveResponse, TraceStep } from './ragClient'

export interface StreamAskHandlers {
  onRetrieval: (res: RetrieveResponse) => void
  onDelta: (chunk: string) => void
  onDone: (info: { elapsed_ms: number; ttft_ms?: number | null; gen_ms?: number; trace?: TraceStep }) => void
  onError?: (msg: string) => void
}

function dispatchSseBlock(block: string, handlers: StreamAskHandlers) {
  let eventName = 'message'
  const dataLines: string[] = []
  for (const rawLine of block.split(/\r?\n/)) {
    if (rawLine.startsWith('event:')) eventName = rawLine.slice(6).trim()
    else if (rawLine.startsWith('data:')) dataLines.push(rawLine.slice(5).trim())
  }
  if (!dataLines.length) return
  const payload = JSON.parse(dataLines.join('\n')) as Record<string, unknown>
  if (eventName === 'retrieval') handlers.onRetrieval(payload as unknown as RetrieveResponse)
  else if (eventName === 'delta') handlers.onDelta(String(payload.content ?? ''))
  else if (eventName === 'done') {
    handlers.onDone({
      elapsed_ms: Number(payload.elapsed_ms ?? 0),
      ttft_ms: payload.ttft_ms == null ? null : Number(payload.ttft_ms),
      gen_ms: payload.gen_ms == null ? undefined : Number(payload.gen_ms),
      trace: payload.trace as TraceStep | undefined,
    })
  } else if (eventName === 'error') {
    const msg = String(payload.message ?? '流式生成失败')
    if (handlers.onError) handlers.onError(msg)
    else throw new Error(msg)
  }
}

export async function streamAskQuestion(
  token: string,
  body: Record<string, unknown>,
  handlers: StreamAskHandlers,
): Promise<void> {
  const resp = await fetch(apiUrl('/api/v1/rag/ask/stream'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  })
  if (!resp.ok) throw new Error((await resp.text()) || `HTTP ${resp.status}`)
  if (!resp.body) throw new Error('浏览器不支持流式响应')

  const reader = resp.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  while (true) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const blocks = buffer.split(/\r?\n\r?\n/)
    buffer = blocks.pop() ?? ''
    for (const b of blocks) {
      if (b.trim()) dispatchSseBlock(b, handlers)
    }
  }
  if (buffer.trim()) dispatchSseBlock(buffer, handlers)
}
