import { useEffect, useState } from 'react'

/** The server's scoring rules (backend/priorscope/pipeline/scoring.py), repeated here so a what-if is instant.
 *  A claim's overlap is the strongest verified label among the papers that count; the idea's overlap is the
 *  mean over claims. Unverified quotes are already "unsupported" in the report, so they weigh nothing. */
export const WEIGHTS: Record<string, number> = { anticipates: 1, partial: 0.5, related: 0.15, unrelated: 0, unsupported: 0 }

export interface Score { perClaim: Record<string, number>; overlap: number; verdict: string; judged: number }

export function score(papers: any[], claims: any[], hidden: Set<string>): Score {
  const perClaim: Record<string, number> = {}
  claims.forEach((c) => { perClaim[c.id] = 0 })
  let judged = 0
  for (const p of papers) {
    if (hidden.has(p.key)) continue
    judged++
    for (const j of p.judgements) {
      if (j.claim_id in perClaim) perClaim[j.claim_id] = Math.max(perClaim[j.claim_id], WEIGHTS[j.label] || 0)
    }
  }
  const vals = Object.values(perClaim)
  const overlap = vals.length ? Math.round((vals.reduce((a, b) => a + b, 0) / vals.length) * 1000) / 1000 : 0
  return { perClaim, overlap, verdict: verdict(overlap, vals, judged), judged }
}

export function verdict(overlap: number, perClaim: number[], judged: number): string {
  if (judged === 0) return 'inconclusive'
  if (perClaim.some((v) => v >= 1) && overlap >= 0.5) return 'likely_anticipated'
  if (perClaim.some((v) => v >= 1) || overlap >= 0.3) return 'partly_anticipated'
  if (perClaim.some((v) => v >= 0.5)) return 'partial_overlap_found'
  return 'no_anticipating_evidence_found'
}

/** Papers hidden from the score for one report. Kept in this browser only; the saved report never changes. */
export function useHidden(reportKey: string) {
  const store = `priorscope.hidden.${reportKey}`
  const [hidden, setHidden] = useState<Set<string>>(() => {
    try { return new Set(JSON.parse(localStorage.getItem(store) || '[]')) } catch { return new Set() }
  })
  useEffect(() => {
    try { hidden.size ? localStorage.setItem(store, JSON.stringify([...hidden])) : localStorage.removeItem(store) } catch { /* private mode */ }
  }, [hidden, store])
  const toggle = (key: string) => setHidden((h) => { const n = new Set(h); n.has(key) ? n.delete(key) : n.add(key); return n })
  return { hidden, toggle, clear: () => setHidden(new Set()) }
}

/** Overlap level of one claim, for colour and words. */
export function level(v: number): 'hit' | 'part' | 'rel' | 'none' {
  return v >= 1 ? 'hit' : v >= 0.5 ? 'part' : v > 0 ? 'rel' : 'none'
}
export const LEVEL_TEXT = { hit: 'Already done', part: 'Partly done', rel: 'Related work only', none: 'Nothing close found' }
