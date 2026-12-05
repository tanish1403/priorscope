import { ReactNode, createContext, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink } from 'react-router-dom'

/** Sets the browser tab title, so history, bookmarks and tabs say where you are. */
export function useTitle(...parts: (string | undefined | false)[]) {
  const t = parts.filter(Boolean).join(' – ')
  useEffect(() => { document.title = t ? `${t} – Priorscope` : 'Priorscope' }, [t])
}

/** The project a nested page (idea, report, run) belongs to, for its breadcrumb. */
export const ProjectCtx = createContext<{ pid: string; name: string }>({ pid: '', name: '' })
export const useProject = () => useContext(ProjectCtx)

/** Where you are, as a trail of links. The last item is the current page and is not a link. */
export function Crumbs({ items }: { items: { to?: string; label: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="crumbs">
      <ol>
        {items.map((c, i) => (
          <li key={i}>{c.to && i < items.length - 1 ? <Link to={c.to}>{c.label}</Link> : <span aria-current="page">{c.label}</span>}</li>
        ))}
      </ol>
    </nav>
  )
}

/** The standard trail for pages inside a project. */
export function ProjectCrumbs({ tail }: { tail: { to?: string; label: string }[] }) {
  const { pid, name } = useProject()
  return <Crumbs items={[{ to: '/projects', label: 'Projects' }, { to: `/p/${pid}`, label: name }, ...tail]} />
}

export function Err({ msg, advice }: { msg?: string; advice?: string[] }) {
  if (!msg) return null
  return (
    <div className="banner bad" role="alert">
      <strong>Problem:</strong> {msg}
      {advice && advice.length > 0 && <ul>{advice.map((a, i) => <li key={i}>{a}</li>)}</ul>}
    </div>
  )
}

export function Note({ kind = 'info', title, children }: { kind?: 'info' | 'warn' | 'ok' | 'bad'; title?: string; children: ReactNode }) {
  return <div className={`banner ${kind === 'info' ? '' : kind}`}>{title && <strong>{title}</strong>} {children}</div>
}

const ICON: Record<string, string> = { ok: '✓', warn: '!', bad: '✕', info: 'i' }
/** Status is always icon + text, never colour alone. */
export function Badge({ kind = 'info', children }: { kind?: 'ok' | 'warn' | 'bad' | 'info' | ''; children: ReactNode }) {
  return <span className={`badge ${kind}`}>{kind && <span aria-hidden="true">{ICON[kind]}</span>}{children}</span>
}

export function Loading({ what = 'Loading' }: { what?: string }) {
  return <p role="status" className="muted">{what}…</p>
}

export function Meter({ value, label }: { value: number; label: string }) {
  const pct = Math.round(Math.max(0, Math.min(1, value)) * 100)
  return (
    <div className="row" style={{ gap: '.5rem' }}>
      <div className="meter" role="img" aria-label={`${label}: ${pct} percent`} style={{ flex: 1 }}><span style={{ width: `${pct}%` }} /></div>
      <span className="small">{pct}%</span>
    </div>
  )
}

export function Tabs({ items }: { items: { to: string; label: string; end?: boolean }[] }) {
  return (
    <nav className="tabs" aria-label="Project sections">
      {items.map((t) => <NavLink key={t.to} to={t.to} end={t.end}>{t.label}</NavLink>)}
    </nav>
  )
}

/** Native <dialog>: focus trap, Escape and aria-modal come from the browser. */
export function Confirm({ open, title, children, confirmLabel = 'Confirm', danger, onCancel, onConfirm, disabled }: {
  open: boolean; title: string; children: ReactNode; confirmLabel?: string; danger?: boolean; disabled?: boolean
  onCancel: () => void; onConfirm: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current
    if (!d) return
    if (open && !d.open) d.showModal()
    if (!open && d.open) d.close()
  }, [open])
  return (
    <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onCancel() }} aria-labelledby="dlg-title">
      <h2 id="dlg-title" style={{ marginTop: 0 }}>{title}</h2>
      {children}
      <div className="row end" style={{ marginTop: '1rem' }}>
        <button onClick={onCancel}>Cancel</button>
        <button className={danger ? 'danger' : 'primary'} onClick={onConfirm} disabled={disabled}>{confirmLabel}</button>
      </div>
    </dialog>
  )
}

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [advice, setAdvice] = useState<string[]>([])
  async function run<T>(fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(true); setError(''); setAdvice([])
    try { return await fn() } catch (e: any) { setError(e.message || 'Something went wrong.'); setAdvice(e.advice || []) } finally { setBusy(false) }
  }
  return { busy, error, advice, run, clear: () => setError('') }
}

export const KIND_LABEL: Record<string, string> = { problem: 'Problem', method: 'Method', setting: 'Setting', contribution: 'Contribution' }
export const LABEL_TEXT: Record<string, string> = {
  anticipates: 'Anticipates', partial: 'Partial overlap', related: 'Related only', unrelated: 'Unrelated', unsupported: 'Unsupported (dropped)' }
export const LABEL_KIND: Record<string, 'ok' | 'warn' | 'bad' | 'info' | ''> = {
  anticipates: 'bad', partial: 'warn', related: 'info', unrelated: '', unsupported: '' }
export const VERDICT_KIND: Record<string, 'ok' | 'warn' | 'bad' | 'info'> = {
  no_anticipating_evidence_found: 'info', partial_overlap_found: 'warn', partly_anticipated: 'warn', likely_anticipated: 'bad', inconclusive: 'warn' }
export const CONF_KIND: Record<string, 'ok' | 'warn' | 'bad'> = { high: 'ok', medium: 'warn', low: 'bad' }


/* ---------- visual components ---------- */
const ICONS: Record<string, ReactNode> = {
  desk: <><rect x="3" y="3" width="7" height="9" rx="1.5" /><rect x="14" y="3" width="7" height="5" rx="1.5" /><rect x="14" y="12" width="7" height="9" rx="1.5" /><rect x="3" y="16" width="7" height="5" rx="1.5" /></>,
  projects: <path d="M3 7a2 2 0 012-2h4l2 2h8a2 2 0 012 2v8a2 2 0 01-2 2H5a2 2 0 01-2-2z" />,
  models: <><rect x="7" y="7" width="10" height="10" rx="2" /><path d="M9 3v2M15 3v2M9 19v2M15 19v2M3 9h2M3 15h2M19 9h2M19 15h2" /></>,
  sources: <><path d="M12 3l9 5-9 5-9-5z" /><path d="M3 13l9 5 9-5" /></>,
  settings: <><path d="M4 7h9M19 7h1M4 17h1M11 17h9" /><circle cx="16" cy="7" r="2.2" /><circle cx="8" cy="17" r="2.2" /></>,
  health: <path d="M3 12h4l2-6 4 12 2-6h6" />,
  search: <><circle cx="11" cy="11" r="6.5" /><path d="M16 16l4.5 4.5" /></>,
  finder: <><path d="M5 4h10l4 4v12H5z" /><path d="M14 4v5h5M8 13h8M8 17h5" /></>,
  sun: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
  moon: <path d="M20 14.5A8 8 0 019.5 4a8 8 0 1010.5 10.5z" />,
  auto: <><circle cx="12" cy="12" r="8.5" /><path d="M12 3.5v17a8.5 8.5 0 000-17z" fill="currentColor" /></>,
}
export function Icon({ name }: { name: string }) {
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[name]}</svg>
}

/** The mark: a scope reticle with the one highlighted hit. */
export function Logo() {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round">
      <circle cx="15" cy="15" r="10" /><path d="M15 2.5v4M15 23.5v4M2.5 15h4M23.5 15h4" />
      <circle cx="20.5" cy="10.5" r="3.4" fill="var(--marker)" stroke="none" />
    </svg>
  )
}

export function ReticleBg({ className = 'reticle-bg' }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 200 200" fill="none" stroke="currentColor" aria-hidden="true">
      {[90, 66, 42, 18].map((r) => <circle key={r} cx="100" cy="100" r={r} strokeWidth="1.2" />)}
      <path d="M100 0v200M0 100h200" strokeWidth="1" />
    </svg>
  )
}

export const VERDICT_TITLE: Record<string, string> = {
  no_anticipating_evidence_found: 'No anticipating evidence found',
  partial_overlap_found: 'Partial overlap with earlier work',
  partly_anticipated: 'Parts of it are already published',
  likely_anticipated: 'Largely already published',
  inconclusive: 'Inconclusive',
}
export const VERDICT_COLOR: Record<string, string> = {
  no_anticipating_evidence_found: 'var(--rel)', partial_overlap_found: 'var(--part)', partly_anticipated: 'var(--part)',
  likely_anticipated: 'var(--hit)', inconclusive: 'var(--ink-2)',
}

/** Overlap gauge. Blue for "nothing found" on purpose: green would read as a promise of novelty. */
export function Gauge({ value, color, label = 'overlap with earlier work', size }: { value: number; color: string; label?: string; size?: string }) {
  const pct = Math.max(0, Math.min(1, value || 0))
  const r = 80, len = 2 * Math.PI * r
  return (
    <svg className="gauge" style={size ? { width: size, height: size } : undefined} viewBox="0 0 200 200" role="img" aria-label={`${Math.round(pct * 100)} percent ${label}`}>
      {[0, 90, 180, 270].map((a) => <line key={a} className="tick" x1="100" y1="3" x2="100" y2="11" transform={`rotate(${a} 100 100)`} />)}
      <circle className="track" cx="100" cy="100" r={r} />
      <circle className="arc" cx="100" cy="100" r={r} stroke={color} strokeDasharray={len} strokeDashoffset={len * (1 - pct)} style={{ ['--len' as any]: len }} />
      <text x="100" y="108" textAnchor="middle" fontSize="46">{Math.round(pct * 100)}<tspan fontSize="22" dx="1">%</tspan></text>
      <text className="cap" x="100" y="130" textAnchor="middle">{label.split(' ').slice(0, 2).join(' ')}</text>
      <text className="cap" x="100" y="141" textAnchor="middle">{label.split(' ').slice(2).join(' ')}</text>
    </svg>
  )
}

/** One shape per label so colour is never the only signal. */
export function Glyph({ label }: { label?: string }) {
  const s = { className: 'glyph' as const, viewBox: '0 0 20 20', 'aria-hidden': true as const }
  switch (label) {
    case 'anticipates': return <svg {...s}><circle cx="10" cy="10" r="7.5" fill="var(--hit)" /></svg>
    case 'partial': return <svg {...s}><circle cx="10" cy="10" r="7" fill="none" stroke="var(--part)" strokeWidth="2" /><path d="M10 3a7 7 0 000 14z" fill="var(--part)" /></svg>
    case 'related': return <svg {...s}><circle cx="10" cy="10" r="7" fill="none" stroke="var(--rel)" strokeWidth="2.2" /></svg>
    case 'unsupported': return <svg {...s}><circle cx="10" cy="10" r="6.5" fill="none" stroke="var(--ink-2)" strokeWidth="1.6" strokeDasharray="3 2.4" /></svg>
    case 'unrelated': return <svg {...s}><circle cx="10" cy="10" r="2" fill="var(--ink-2)" opacity=".5" /></svg>
    default: return <svg {...s} />
  }
}

const STAGES = ['Claims', 'Queries', 'Search', 'Rank', 'Read', 'Judge', 'Score']
export function stageOf(progress: string, status: string): number {
  if (status === 'done') return STAGES.length
  const p = (progress || '').toLowerCase()
  if (p.startsWith('extracting')) return 0
  if (p.startsWith('writing')) return 1
  if (p.startsWith('searching')) return 2
  if (p.startsWith('ranking')) return 3
  if (p.startsWith('reading')) return 4
  if (p.startsWith('judging') || p.startsWith('reusing')) return 5
  return p ? 6 : -1
}
export function Pipeline({ progress, status }: { progress: string; status: string }) {
  const cur = stageOf(progress, status)
  return (
    <ol className="pipe" aria-label="Stages of a check">
      {STAGES.map((n, i) => (
        <li key={n} className={i < cur ? 'done' : i === cur ? 'cur' : ''} aria-current={i === cur ? 'step' : undefined}>
          {n}{i < cur && <span className="sr"> (done)</span>}
        </li>
      ))}
    </ol>
  )
}
