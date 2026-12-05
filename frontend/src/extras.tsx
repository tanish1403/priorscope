import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { get, put } from './api'
import { Icon, LABEL_TEXT } from './ui'

/* ------------------------------------------------------------------ evidence map */
const EDGE: Record<string, { color: string; w: number; dash?: string }> = {
  anticipates: { color: 'var(--hit)', w: 3.4 },
  partial: { color: 'var(--part)', w: 2.4, dash: '7 4' },
  related: { color: 'var(--rel)', w: 1.6, dash: '2 4' },
}
const trunc = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + '…' : s)

export function EvidenceMap({ claims, papers, filter, onClaim, onPaper }: {
  claims: any[]; papers: any[]; filter: string; onClaim: (id: string) => void; onPaper: (n: number) => void
}) {
  const [hot, setHot] = useState<string>('')          // "c:C1" or "p:3"
  const W = 700, H = 440, cx = W / 2, cy = H / 2
  const cols = papers.slice(0, 10)
  const pos = useMemo(() => {
    const cp = claims.map((c, i) => {
      const a = (i / Math.max(claims.length, 1)) * Math.PI * 2 - Math.PI / 2
      return { id: c.id, x: cx + Math.cos(a) * 82, y: cy + Math.sin(a) * 82 }
    })
    const pp = cols.map((p, i) => {
      const a = (i / Math.max(cols.length, 1)) * Math.PI * 2 - Math.PI / 2
      return { n: i + 1, p, a, x: cx + Math.cos(a) * 235, y: cy + Math.sin(a) * 150 }
    })
    return { cp, pp }
  }, [claims, cols.length])
  const edges = pos.cp.flatMap((c) => pos.pp.map((q) => {
    const l = q.p.judgements.find((j: any) => j.claim_id === c.id)?.label
    return l && EDGE[l] ? { c, q, l } : null
  }).filter(Boolean) as any[])
  const dim = (c: string, n: number) => hot && hot !== `c:${c}` && hot !== `p:${n}`
  const act = (e: React.KeyboardEvent, f: () => void) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); f() } }
  return (
    <div className="emap">
      <svg viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Evidence map: your claims in the middle, the closest papers around them. Lines join a claim to a paper that overlaps it.">
        <ellipse cx={cx} cy={cy} rx="235" ry="150" className="ring" /><circle cx={cx} cy={cy} r="82" className="ring" />
        {edges.map(({ c, q, l }) => {
          const e = EDGE[l]
          const on = hot === `c:${c.id}` || hot === `p:${q.n}`
          return <line key={`${c.id}-${q.n}`} x1={c.x} y1={c.y} x2={q.x} y2={q.y} stroke={e.color} strokeWidth={on ? e.w + 1.4 : e.w}
            strokeDasharray={e.dash} strokeLinecap="round" opacity={dim(c.id, q.n) ? 0.12 : on ? 1 : 0.75} />
        })}
        {pos.cp.map((c) => (
          <g key={c.id} tabIndex={0} role="button" aria-pressed={filter === c.id} aria-label={`Claim ${c.id}: ${claims.find((x) => x.id === c.id)?.text}. Show only this claim.`}
            className={`mnode claim${filter === c.id ? ' sel' : ''}`} onClick={() => onClaim(c.id)} onKeyDown={(e) => act(e, () => onClaim(c.id))}
            onMouseEnter={() => setHot(`c:${c.id}`)} onMouseLeave={() => setHot('')} onFocus={() => setHot(`c:${c.id}`)} onBlur={() => setHot('')}>
            <circle cx={c.x} cy={c.y} r="19" /><text x={c.x} y={c.y + 4.5} textAnchor="middle">{c.id}</text>
          </g>
        ))}
        {pos.pp.map((q) => {
          const right = Math.cos(q.a) >= -0.15
          const top = [...q.p.judgements].sort((a: any, b: any) => (EDGE[b.label]?.w || 0) - (EDGE[a.label]?.w || 0))[0]?.label
          return (
            <g key={q.n} tabIndex={0} role="button" aria-label={`Paper ${q.n}: ${q.p.title}. Strongest overlap: ${top ? LABEL_TEXT[top] : 'none'}. Jump to its evidence.`}
              className="mnode paper" onClick={() => onPaper(q.n)} onKeyDown={(e) => act(e, () => onPaper(q.n))}
              onMouseEnter={() => setHot(`p:${q.n}`)} onMouseLeave={() => setHot('')} onFocus={() => setHot(`p:${q.n}`)} onBlur={() => setHot('')}
              opacity={hot && hot !== `p:${q.n}` && !edges.some((e) => hot === `c:${e.c.id}` && e.q.n === q.n) ? 0.4 : 1}>
              <title>{q.p.title}</title>
              <circle cx={q.x} cy={q.y} r="15" className={top || 'none'} /><text x={q.x} y={q.y + 4} textAnchor="middle" className="n">P{q.n}</text>
              <text x={q.x + (right ? 21 : -21)} y={q.y + 4} textAnchor={right ? 'start' : 'end'} className="t">{trunc(q.p.title, 26)}</text>
            </g>
          )
        })}
      </svg>
      <ul className="legend" aria-label="Line legend">
        <li><svg width="30" height="8" aria-hidden="true"><line x1="0" y1="4" x2="30" y2="4" stroke="var(--hit)" strokeWidth="3.4" strokeLinecap="round" /></svg>Anticipates</li>
        <li><svg width="30" height="8" aria-hidden="true"><line x1="0" y1="4" x2="30" y2="4" stroke="var(--part)" strokeWidth="2.4" strokeDasharray="7 4" /></svg>Partial overlap</li>
        <li><svg width="30" height="8" aria-hidden="true"><line x1="0" y1="4" x2="30" y2="4" stroke="var(--rel)" strokeWidth="1.6" strokeDasharray="2 4" strokeLinecap="round" /></svg>Related only</li>
      </ul>
    </div>
  )
}

/* ------------------------------------------------------------------ live progress */
export function useElapsed(active: boolean) {
  const [s, setS] = useState(0)
  useEffect(() => {
    if (!active) return
    setS(0)
    const t = setInterval(() => setS((x) => x + 1), 1000)
    return () => clearInterval(t)
  }, [active])
  return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`
}

/** "Judging paper 4/12: ..." becomes a determinate bar. Anything else stays indeterminate. */
export function LiveBar({ progress, active }: { progress: string; active: boolean }) {
  const m = /(\d+)\s*\/\s*(\d+)/.exec(progress || '')
  const pct = m ? Math.round((+m[1] / +m[2]) * 100) : null
  const el = useElapsed(active)
  return (
    <div className="livebar">
      <div className={`track${pct === null ? ' ind' : ''}`} role="progressbar" aria-label="Check progress" aria-valuemin={0} aria-valuemax={100}
        aria-valuenow={pct ?? undefined} aria-valuetext={pct === null ? 'Working' : `${pct} percent`}>
        <span style={pct === null ? undefined : { width: `${pct}%` }} />
      </div>
      <span className="small muted">{pct !== null ? `${pct}% · ` : ''}{el} on this page</span>
    </div>
  )
}

/* ------------------------------------------------------------------ export menu */
export function ExportMenu({ items, label = 'More formats' }: { items: { label: string; href: string }[]; label?: string }) {
  const ref = useRef<HTMLDetailsElement>(null)
  useEffect(() => {
    const h = (e: MouseEvent) => { if (ref.current?.open && !ref.current.contains(e.target as Node)) ref.current.open = false }
    document.addEventListener('mousedown', h)
    return () => document.removeEventListener('mousedown', h)
  }, [])
  return (
    <details className="menu" ref={ref} onKeyDown={(e) => { if (e.key === 'Escape' && ref.current) { ref.current.open = false; ref.current.querySelector('summary')?.focus() } }}>
      <summary className="btn">{label}</summary>
      <div className="pop">{items.map((i) => <a key={i.label} href={i.href} download onClick={() => { if (ref.current) ref.current.open = false }}>{i.label}</a>)}</div>
    </details>
  )
}

export async function copyText(url: string): Promise<boolean> {
  try {
    const r = await fetch(url, { credentials: 'same-origin' })
    if (!r.ok) return false
    await navigator.clipboard.writeText(await r.text())
    return true
  } catch { return false }
}

/* ------------------------------------------------------------------ command palette */
interface Cmd { id: string; label: string; hint?: string; group: string; run: () => void }

export function Palette({ open, onClose, refreshSettings }: { open: boolean; onClose: () => void; refreshSettings: () => void }) {
  const ref = useRef<HTMLDialogElement>(null)
  const nav = useNavigate()
  const [q, setQ] = useState(''), [i, setI] = useState(0)
  const [dyn, setDyn] = useState<Cmd[]>([])
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) { setQ(''); setI(0); d.showModal() }
    if (!open && d.open) d.close()
  }, [open])
  useEffect(() => {
    if (!open) return
    let live = true
    Promise.all([get('/api/projects/overview'), get('/api/projects')]).then(([ov, ps]) => {
      if (!live) return
      const recent: Cmd[] = (ov.recent || []).slice(0, 6).map((r: any) => ({
        id: `r${r.report_id}`, group: 'Recent checks', label: r.idea, hint: r.project,
        run: () => nav(`/p/${r.project_id}/report/${r.report_id}`) }))
      const proj: Cmd[] = (ps || []).slice(0, 12).map((p: any) => ({ id: `p${p.id}`, group: 'Projects', label: p.name, hint: 'Open project', run: () => nav(`/p/${p.id}`) }))
      setDyn([...recent, ...proj])
    }).catch(() => {})
    return () => { live = false }
  }, [open])
  const theme = (t: string) => () => {
    const el = document.documentElement
    if (t === 'light' || t === 'dark') el.setAttribute('data-theme', t); else el.removeAttribute('data-theme')
    put('/api/settings/theme', { theme: t }).then(refreshSettings).catch(() => {})
  }
  const base: Cmd[] = [
    { id: 'new', group: 'Do', label: 'Start a new check', hint: 'Paste an idea on the Desk', run: () => nav('/') },
    { id: 'find', group: 'Do', label: 'Find papers on a topic', hint: 'Top venues and worldwide', run: () => nav('/finder') },
    { id: 'projects', group: 'Go to', label: 'Projects', run: () => nav('/projects') },
    { id: 'models', group: 'Go to', label: 'Models', run: () => nav('/models') },
    { id: 'sources', group: 'Go to', label: 'Sources', run: () => nav('/sources') },
    { id: 'settings', group: 'Go to', label: 'Settings', run: () => nav('/settings') },
    { id: 'health', group: 'Go to', label: 'Health check', run: () => nav('/health') },
    { id: 'welcome', group: 'Go to', label: 'Five-minute setup', run: () => nav('/welcome') },
    { id: 'tl', group: 'Theme', label: 'Light theme', run: theme('light') },
    { id: 'td', group: 'Theme', label: 'Dark theme', run: theme('dark') },
    { id: 'ts', group: 'Theme', label: 'Match my device', run: theme('system') },
  ]
  const all = [...base, ...dyn]
  const shown = useMemo(() => {
    const t = q.trim().toLowerCase()
    return t ? all.filter((c) => `${c.label} ${c.hint || ''} ${c.group}`.toLowerCase().includes(t)) : all
  }, [q, dyn])
  useEffect(() => { setI(0) }, [q])
  const go = (c?: Cmd) => { if (!c) return; onClose(); c.run() }
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') { e.preventDefault(); setI((x) => Math.min(x + 1, shown.length - 1)) }
    else if (e.key === 'ArrowUp') { e.preventDefault(); setI((x) => Math.max(x - 1, 0)) }
    else if (e.key === 'Enter') { e.preventDefault(); go(shown[i]) }
  }
  useEffect(() => { document.getElementById(`cmd-${shown[i]?.id}`)?.scrollIntoView({ block: 'nearest' }) }, [i])
  let last = ''
  return (
    <dialog ref={ref} className="palette" aria-label="Command palette" onClose={onClose} onClick={(e) => { if (e.target === ref.current) onClose() }}>
      <div className="pin"><Icon name="search" />
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={onKey} placeholder="Type a page, project or action" aria-label="Search commands"
          role="combobox" aria-expanded="true" aria-controls="cmd-list" aria-activedescendant={shown[i] ? `cmd-${shown[i].id}` : undefined} />
        <kbd>Esc</kbd></div>
      <ul id="cmd-list" role="listbox" aria-label="Results">
        {shown.length === 0 && <li className="none">Nothing matches “{q}”.</li>}
        {shown.map((c, n) => {
          const head = c.group !== last ? c.group : ''
          last = c.group
          return (
            <li key={c.id} role="presentation">
              {head && <div className="grp">{head}</div>}
              <div id={`cmd-${c.id}`} role="option" aria-selected={n === i} className={n === i ? 'on' : ''} onMouseMove={() => setI(n)} onClick={() => go(c)}>
                <span>{c.label}</span>{c.hint && <span className="h">{c.hint}</span>}
              </div>
            </li>
          )
        })}
      </ul>
    </dialog>
  )
}
