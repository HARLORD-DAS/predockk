import { supabase } from './supabase'

const API_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || ''

export async function authHeaders(): Promise<Record<string, string>> {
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

export async function apiFetchText(path: string): Promise<string> {
  const auth = await authHeaders()
  const resp = await fetch(`${API_BASE}${path}`, { headers: auth })
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}`)
  }
  return resp.text()
}

export async function uploadWithProgress<T>(
  path: string,
  formData: FormData,
  onProgress: (pct: number) => void,
): Promise<T> {
  const auth = await authHeaders()
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `${API_BASE}${path}`)
    for (const [k, v] of Object.entries(auth)) {
      xhr.setRequestHeader(k, v)
    }
    xhr.upload.onprogress = (evt) => {
      if (evt.lengthComputable) {
        onProgress(Math.round((evt.loaded / evt.total) * 100))
      }
    }
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try {
          resolve(JSON.parse(xhr.responseText) as T)
        } catch {
          reject(new Error('Invalid JSON response from server'))
        }
      } else {
        try {
          const parsed = JSON.parse(xhr.responseText)
          reject(new Error(parsed.detail || `HTTP ${xhr.status}`))
        } catch {
          reject(new Error(xhr.responseText || `HTTP ${xhr.status}`))
        }
      }
    }
    xhr.onerror = () => reject(new Error('Network error during file upload'))
    xhr.send(formData)
  })
}
