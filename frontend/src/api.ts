import { useEffect, useRef, useState } from 'react'

export class ApiError extends Error {
  status: number
  advice: string[]
  constructor(status: number, message: string, advice: string[] = []) {
    super(message)
    this.status = status
    this.advice = advice
  }
}

let csrf = ''
export const setCsrf = (c: string) => { csrf = c }

export async function api<T = any>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  let payload: BodyInit | undefined
  if (body instanceof FormData) payload = body
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf
  let res: Response
  try { res = await fetch(url, { method, headers, body: payload, credentials: 'same-origin' }) }
  catch { throw new ApiError(0, 'Could not reach Priorscope. Is it still running?') }
  if (res.status === 401 && !url.startsWith('/api/auth/')) window.dispatchEvent(new Event('priorscope:unauth'))
  if (!res.ok) {
    let msg = res.statusText, advice: string[] = []
    try {
      const j = await res.json()
      const d = j.detail
      if (typeof d === 'string') msg = d
      else if (d && typeof d === 'object' && !Array.isArray(d)) { msg = d.message || msg; advice = d.advice || [] }
      else if (Array.isArray(d)) msg = d.map((e: any) => e.msg).join('; ')
    } catch { /* not JSON */ }
    // 405 on an API path means the server has no such route: it is older than this page.
    if (res.status === 405 && url.startsWith('/api/'))
      msg = 'The Priorscope server that is running is older than this page. Stop it, start it again with “priorscope serve”, then reload this page.'
    throw new ApiError(res.status, msg, advice)
  }
  const ct = res.headers.get('content-type') || ''
  return (ct.includes('json') ? res.json() : res.text()) as Promise<T>
}

export const get = <T = any>(u: string) => api<T>('GET', u)
export const post = <T = any>(u: string, b: unknown = {}) => api<T>('POST', u, b)
export const put = <T = any>(u: string, b: unknown = {}) => api<T>('PUT', u, b)
export const patch = <T = any>(u: string, b: unknown = {}) => api<T>('PATCH', u, b)
export const del = <T = any>(u: string) => api<T>('DELETE', u)

/** Load data once (and again when `deps` change). */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string>('')
  const [loading, setLoading] = useState(true)
  const reload = useRef(() => {})
  reload.current = () => {
    setLoading(true)
    fn().then((d) => { setData(d); setError('') }).catch((e) => setError(e.message)).finally(() => setLoading(false))
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { reload.current() }, deps)
  return { data, error, loading, reload: () => reload.current(), setData }
}

/** Call `fn` every `ms` while `active` is true. */
export function usePoll(fn: () => void, ms: number, active: boolean) {
  const f = useRef(fn)
  f.current = fn
  useEffect(() => {
    if (!active) return
    const t = setInterval(() => f.current(), ms)
    return () => clearInterval(t)
  }, [ms, active])
}

export const fmtDate = (s?: string) => (s ? new Date(s + (s.endsWith('Z') ? '' : 'Z')).toLocaleString() : '')
