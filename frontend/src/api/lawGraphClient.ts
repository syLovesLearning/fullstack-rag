import { apiRequest } from './client'
import type { ClaimItem } from './ragClient'

export interface FavorStats {
  employee: number
  employer: number
  partial: number
  unknown: number
}

export interface LawNode {
  law_id: string
  law_name: string
  article: string
  label: string
  case_count: number
  favor_stats: FavorStats
  full_text: string
  source_file: string
  source_chunk_index: number | null
}

export interface CaseNode {
  doc_id: string
  file_name: string
  favor_party: 'employee' | 'employer' | 'partial' | 'unknown'
  favor_reason: string
  claims: string[]
  outcomes: string[]
  claim_items: ClaimItem[]
  linked_law_ids: string[]
}

export interface LawCaseEdge {
  law_id: string
  doc_id: string
  citations: string[]
}

export interface LawGraphResponse {
  laws: LawNode[]
  cases: CaseNode[]
  edges: LawCaseEdge[]
}

export function fetchLawGraph(token: string, limitLaws = 12, limitCases = 20): Promise<LawGraphResponse> {
  return apiRequest<LawGraphResponse>(
    `/api/v1/rag/law-graph?limit_laws=${limitLaws}&limit_cases=${limitCases}`,
    { token },
  )
}
