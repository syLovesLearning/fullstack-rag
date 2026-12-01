export interface UserInfo {
  user_id?: string
  id?: string
  username: string
  role: 'admin' | 'user' | 'readonly'
  groups: string[]
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: UserInfo
}

const BASE = ((import.meta as unknown as { env?: { BASE_URL?: string } }).env?.BASE_URL || '/').replace(/\/?$/, '/')

export function apiUrl(path: string): string {
  const clean = path.replace(/^\/+/, '')
  return `${BASE}${clean}`
}

export async function apiRequest<T>(
  path: string,
  options: { method?: string; token?: string; body?: unknown } = {},
): Promise<T> {
  const headers: Record<string, string> = {}
  if (options.token) headers.Authorization = `Bearer ${options.token}`
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'

  const resp = await fetch(apiUrl(path), {
    method: options.method || 'GET',
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
  })
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`
    try {
      const err = await resp.json()
      if (err?.detail) detail = `${resp.status}: ${typeof err.detail === 'string' ? err.detail : JSON.stringify(err.detail)}`
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await resp.json()) as T
}

export async function fetchAuthMode(): Promise<{ env: string; require_passcode: boolean }> {
  return apiRequest('/api/v1/auth/mode')
}

export async function devLogin(username: string, role: string, groups: string[]): Promise<AuthResponse> {
  return apiRequest('/api/v1/auth/dev-login', { method: 'POST', body: { username, role, groups } })
}

export async function passcodeLogin(passcode: string): Promise<AuthResponse> {
  return apiRequest('/api/v1/auth/passcode-login', { method: 'POST', body: { passcode } })
}

export async function loginUser(username: string, password: string): Promise<AuthResponse> {
  return apiRequest('/api/v1/auth/login', { method: 'POST', body: { username, password } })
}

export async function registerUser(
  username: string,
  password: string,
  role: string,
  groups: string[],
): Promise<AuthResponse> {
  return apiRequest('/api/v1/auth/register', { method: 'POST', body: { username, password, role, groups } })
}

export async function fetchMe(token: string): Promise<UserInfo> {
  return apiRequest('/api/v1/auth/me', { token })
}
