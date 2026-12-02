import { apiRequest, apiUrl } from './client'

export interface ClaimItem {
  claim: string
  key_fact: string
  citation: string
  verdict: 'supported' | 'partial' | 'rejected' | 'withdrawn' | 'unknown'
  outcome: string
}

export interface CaseDetail {
  initiator?: 'employee' | 'employer' | 'both' | 'unknown'
  claim_items?: ClaimItem[]
  illegal_party?: 'employer' | 'employee' | 'none'
  illegal_acts?: string[]
  duration_months?: number | null
  duration_note?: string
  hearing_count?: number | null
  court_fee?: string
}

export interface RagDocument {
  id: string
  file_name: string
  file_size: number
  status: 'PENDING' | 'PROCESSING' | 'READY' | 'FAILED'
  total_chunks: number
  processed_chunks: number
  error_msg: string
  claims: string[]
  outcomes: string[]
  favor_party: 'employee' | 'employer' | 'partial' | 'unknown'
  favor_reason: string
  case_detail?: CaseDetail
}

export interface ChunkItem {
  id: string
  doc_id: string
  chunk_index: number
  char_count: number
  content: string
}

export interface TraceStep {
  step: string
  title: string
  elapsed_ms: number
  detail: Record<string, unknown>
}

export interface SourceChunk {
  chunk_id: string
  doc_id: string
  file_name: string
  chunk_index: number
  score: number
  vector_score: number | null
  vector_rank: number | null
  bm25_score: number | null
  bm25_rank: number | null
  content: string
  context_text?: string | null
}

export interface PkulawHit {
  rank: number
  title: string
  meta: string
  content: string
  citation?: string
}

export interface CaseCard {
  doc_id: string; file_name: string; card_type: 'case' | 'law'; favor_party: string
  favor_reason: string; citations: string[]; key_facts: string[]; outcomes: string[]
}

export interface RetrieveResponse {
  query: string
  search_mode: string
  provider: string
  elapsed_ms: number
  traces: TraceStep[]
  sources: SourceChunk[]
  pkulaw_sources: PkulawHit[]
  case_cards?: CaseCard[]
  rewritten_query?: string | null
  refused?: boolean
  mcp_fallback_triggered?: boolean
  case_slots?: Record<string, string>
}

export interface AskResponse extends RetrieveResponse {
  answer: string
}

export interface EvalCase {
  id: string
  question: string
  expected_keyword: string
  expected_answer: string
  source_doc_id: string | null
  source_chunk_idx: number | null
  category: string
  context_history?: { role: string; content: string }[]
  last_hit: boolean | null
  last_rank: number | null
  last_score: number | null
  last_faithful?: boolean | null
  last_faithfulness_detail?: { faithfulness_ok?: boolean; oob_citations?: number[]; hallucinated_articles?: string[] }
}

export const fetchPkulawStatus = (token: string) =>
  apiRequest<{ configured: boolean; endpoint: string }>('/api/v1/rag/pkulaw/status', { token })
export interface PagedDocuments { items: RagDocument[]; total: number; page: number; page_size: number }
export const listDocuments = (token: string) => apiRequest<RagDocument[]>('/api/v1/rag/documents', { token })
export const listDocumentsPaged = (token: string, page = 1, pageSize = 20, keyword = '', docType = 'all') =>
  apiRequest<PagedDocuments>(
    `/api/v1/rag/documents?page=${page}&page_size=${pageSize}&keyword=${encodeURIComponent(keyword)}&doc_type=${encodeURIComponent(docType)}`,
    { token },
  )
export const listDocumentChunks = (token: string, docId: string, limit = 200) =>
  apiRequest<ChunkItem[]>(`/api/v1/rag/documents/${docId}/chunks?limit=${limit}`, { token })
export const deleteDocument = (token: string, docId: string) =>
  apiRequest<{ deleted: boolean }>(`/api/v1/rag/documents/${docId}`, { method: 'DELETE', token })

export async function uploadDocument(token: string, file: File): Promise<RagDocument> {
  const form = new FormData()
  form.append('file', file)
  const resp = await fetch(apiUrl('/api/v1/rag/documents/upload'), {
    method: 'POST',
    headers: { Authorization: `Bearer ${token}` },
    body: form,
  })
  if (!resp.ok) throw new Error(`${resp.status} ${resp.statusText}`)
  return (await resp.json()) as RagDocument
}

export const retrieveChunks = (token: string, body: unknown) =>
  apiRequest<RetrieveResponse>('/api/v1/rag/retrieve', { method: 'POST', token, body })
export const askQuestion = (token: string, body: unknown) =>
  apiRequest<AskResponse>('/api/v1/rag/ask', { method: 'POST', token, body })

export const listEvalCases = (token: string) => apiRequest<EvalCase[]>('/api/v1/rag/eval/cases', { token })
export const createEvalCase = (token: string, body: unknown) =>
  apiRequest<EvalCase>('/api/v1/rag/eval/cases', { method: 'POST', token, body })
export const updateEvalCase = (token: string, id: string, body: unknown) =>
  apiRequest<EvalCase>(`/api/v1/rag/eval/cases/${id}`, { method: 'PUT', token, body })
export const deleteEvalCase = (token: string, id: string) =>
  apiRequest<{ deleted: boolean }>(`/api/v1/rag/eval/cases/${id}`, { method: 'DELETE', token })
export const generateEvalCases = (token: string, body: { doc_id?: string; count: number }) =>
  apiRequest<EvalCase[]>('/api/v1/rag/eval/generate', { method: 'POST', token, body })
export const runEvalSuite = (token: string, searchMode: string, topK: number, withFaithfulness = false) =>
  apiRequest<{ total: number; hits: number; hit_rate: number; faithful_count?: number; faithfulness_rate?: number; cases: EvalCase[] }>(
    `/api/v1/rag/eval/run?search_mode=${searchMode}&top_k=${topK}&with_faithfulness=${withFaithfulness}`,
    { method: 'POST', token },
  )

export interface McpFetchResponse {
  enabled: boolean
  endpoint: string
  tool_name: string
  available_tools: string[]
  arguments_used: Record<string, unknown>
  items: PkulawHit[]
  raw_payload: unknown
  ingested_doc_id: string | null
  error: string
}

export const fetchMcpData = (
  token: string,
  body: {
    query: string
    top_k: number
    endpoint_url?: string
    tool_name?: string
    pkulaw_token?: string
    filters?: Record<string, unknown>
    ingest_to_rag?: boolean
  },
) => apiRequest<McpFetchResponse>('/api/v1/rag/mcp/fetch', { method: 'POST', token, body })

export const postMcpRaw = (
  token: string,
  body: { method: string; params?: Record<string, unknown>; endpoint_url?: string; pkulaw_token?: string; session_id?: string; ingest_to_rag?: boolean; doc_title?: string },
) => apiRequest<{ ok: boolean; endpoint: string; method: string; session_id: string | null; items: PkulawHit[]; ingested_doc_id: string | null; error: string; data: unknown }>(
  '/api/v1/rag/mcp/post',
  { method: 'POST', token, body },
)

export const reextractDocument = (token: string, docId: string, model = 'glm-5.3-flash') =>
  apiRequest<RagDocument>(`/api/v1/rag/documents/${docId}/reextract?model=${encodeURIComponent(model)}`, {
    method: 'POST',
    token,
  })
