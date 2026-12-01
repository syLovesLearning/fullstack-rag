import { apiRequest } from './client'

export interface CompensationRequest {
  tenure_text?: string
  salary_text?: string
  termination_reason?: string
  months_worked?: number | null
  monthly_salary?: number | null
  without_notice?: boolean
  local_avg_salary?: number | null
}

export interface CompensationResult {
  parsed_months: number
  parsed_salary: number
  n_years: number
  multiplier: number
  notice_pay: number
  capped: boolean
  capped_salary: number
  capped_years: number
  total_amount: number
  formula: string
  legal_basis: string[]
  notes: string[]
}

export const estimateCompensation = (token: string, body: CompensationRequest) =>
  apiRequest<CompensationResult>('/api/v1/rag/compensation/estimate', { method: 'POST', token, body })
