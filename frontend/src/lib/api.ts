import { supabase } from './supabase'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || ''

async function authHeaders(): Promise<Record<string, string>> {
  if (!supabase) return {}
  const { data } = await supabase.auth.getSession()
  const token = data.session?.access_token
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers || {})
  const auth = await authHeaders()
  for (const [k, v] of Object.entries(auth)) {
    headers.set(k, v)
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
  })
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const errBody = await resp.json()
      detail = errBody.detail || JSON.stringify(errBody)
    } catch {
      detail = await resp.text()
    }
    throw new Error(detail)
  }
  return resp.json() as Promise<T>
}
