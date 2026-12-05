import { KeyboardEvent, useMemo, useState } from 'react'
import { Glyph, KIND_LABEL, LABEL_TEXT } from './ui'
import { LEVEL_TEXT, level } from './whatif'

export const RANK: Record<string, number> = { anticipates: 3, partial: 2, related: 1, unrelated: 0, unsupported: 0 }
export const LCOLOR: Record<string, string> = { anticipates: 'var(--hit)', partial: 'var(--part)', related: 'var(--rel)', unrelated: 'var(--ink-3)', unsupported: 'var(--ink-3)' }
/** What each label means, in plain words. Shown in legends and tooltips. */
export const LABEL_HELP: Record<string, string> = {
  anticipates: 'The paper already does what this claim says.',
  partial: 'The paper does part of it, or something very close.',
  related: 'Same area, but a different contribution.',
  unrelated: 'Nothing in the paper matches this claim.',
  unsupported: 'The model claimed a match, but its quote is not in the paper, so it counts as nothing.',
}

/** The strongest label a paper earned, for one claim or across all of them. */
export function strongest(p: any, claim = ''): string {
  let best = 'unrelated'
  for (const j of p.judgements) if ((!claim || j.claim_id === claim) && RANK[j.label] > RANK[best]) best = j.label
  return best
}

function EyeIcon({ off }: { off?: boolean }) {
  return (
    <svg className="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z" /><circle cx="12" cy="12" r="3" />
      {off && <path d="M4 4l16 16" />}
    </svg>
  )
}

/** Hide a paper from the score, or bring it back. */
export function HideButton({ p, hidden, onToggle, compact }: { p: any; hidden: boolean; onToggle: (k: string) => void; compact?: boolean }) {
  return (
    <button type="button" className={`hidebtn${hidden ? ' on' : ''}${compact ? ' compact' : ''}`} aria-pressed={hidden} onClick={() => onToggle(p.key)}
      aria-label={`${hidden ? 'Count' : 'Hide'} “${p.title}” ${hidden ? 'in' : 'from'} the overlap score`}
      title={hidden ? 'Hidden from the score. Select to count it again.' : 'Hide from the score to see how much overlap remains without it'}>
      <EyeIcon off={hidden} />{!compact && <span>{hidden ? 'Hidden' : 'Hide'}</span>}
    </button>
  )
}

/** Your idea at the centre, papers around it. Closer = more relevant to the idea; shape and colour = the
 *  strongest verified label; size = citations; a dashed ring = found by following citations. */
export function Orbit({ papers, claim, selected, onSelect, hidden }: { papers: any[]; claim: string; selected: number; onSelect: (n: number) => void; hidden: Set<string> }) {
  const [hover, setHover] = useState(-1)
  const pts = useMemo(() => {
    const rels = papers.map((p) => p.relevance ?? 0)
    const lo = Math.min(...rels), hi = Math.max(...rels), span = hi - lo || 1
    return papers.map((p, i) => {
      const norm = (p.relevance - lo) / span
      const r = 62 + (1 - norm) * 168
      const a = i * 2.39996 - Math.PI / 2      // golden angle: even spread, stable between renders
      const size = 6 + Math.min(9, Math.log10((p.citations || 0) + 1) * 3.4)
      return { x: 260 + r * Math.cos(a), y: 260 + r * Math.sin(a), size, label: strongest(p, claim), p, n: i + 1 }
    })
  }, [papers, claim])
  const key = (e: KeyboardEvent, n: number) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onSelect(n) }
    if (e.key === 'ArrowRight' || e.key === 'ArrowDown') { e.preventDefault(); onSelect(Math.min(papers.length, n + 1)); focusDot(n + 1) }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') { e.preventDefault(); onSelect(Math.max(1, n - 1)); focusDot(n - 1) }
  }
  const sel = pts.find((q) => q.n === selected)
  const hv = pts.find((q) => q.n === hover)
  return (
    <div className="orbit">
      <div className="panel-head">
        <h3>Evidence map</h3>
        <p className="hint">Your idea is in the centre. Papers closer to it are more relevant. Select one to read its evidence.</p>
      </div>
      <svg viewBox="0 0 520 520" role="group" aria-label={`Evidence map: ${papers.length} judged papers around your idea. Use the arrow keys to move between papers.`}>
        {[90, 160, 230].map((r) => <circle key={r} cx="260" cy="260" r={r} className="ring" />)}
        <path d="M260 20v480M20 260h480" className="axis" />
        {sel && <line x1="260" y1="260" x2={sel.x} y2={sel.y} className="tether" />}
        <circle cx="260" cy="260" r="34" className="core" />
        <text x="260" y="257" textAnchor="middle" className="corelabel">Your</text>
        <text x="260" y="272" textAnchor="middle" className="corelabel">idea</text>
        {pts.map((q) => {
          const off = hidden.has(q.p.key)
          const dim = claim && q.label === 'unrelated'
          return (
            <g key={q.p.key} id={`dot-${q.n}`} className={`dot${q.n === selected ? ' on' : ''}${dim ? ' dim' : ''}${off ? ' off' : ''}`} transform={`translate(${q.x} ${q.y})`}
              tabIndex={q.n === (selected || 1) ? 0 : -1} role="button" aria-pressed={q.n === selected}
              aria-label={`P${q.n}: ${q.p.title}. ${LABEL_TEXT[q.label]}${claim ? ` for ${claim}` : ''}.${q.p.via_citations ? ' Found by following citations.' : ''}${off ? ' Hidden from the score.' : ''}`}
              onClick={() => onSelect(q.n)} onKeyDown={(e) => key(e, q.n)} onMouseEnter={() => setHover(q.n)} onMouseLeave={() => setHover(-1)}>
              <circle r={q.size + 9} className="hit" />
              {q.p.via_citations && <circle r={q.size + 4.5} className="via" />}
              <DotShape label={off ? 'unrelated' : q.label} r={q.size} />
              {off && <path d={`M${-q.size - 3} ${q.size + 3}L${q.size + 3} ${-q.size - 3}`} className="strike" />}
              {(q.n <= 6 || q.n === selected) && <text y={-q.size - 6} textAnchor="middle" className="dotnum">P{q.n}</text>}
            </g>
          )
        })}
      </svg>
      {hv && (
        <div className="orbit-tip" style={{ left: `${(hv.x / 520) * 100}%`, top: `${(hv.y / 520) * 100}%` }} aria-hidden="true">
          <strong>P{hv.n}</strong> {hv.p.title.length > 90 ? hv.p.title.slice(0, 88) + '…' : hv.p.title}
          <span>{hidden.has(hv.p.key) ? 'Hidden from the score' : LABEL_TEXT[hv.label]} · {hv.p.year || 'year unknown'}{hv.p.citations != null ? ` · ${hv.p.citations} citations` : ''}</span>
        </div>
      )}
      <Legend extra />
    </div>
  )
}

export function Legend({ extra }: { extra?: boolean }) {
  return (
    <ul className="legend" aria-label="What the marks mean">
      {(['anticipates', 'partial', 'related', 'unrelated'] as const).map((l) => <li key={l} title={LABEL_HELP[l]}><Glyph label={l} /><span><b>{LABEL_TEXT[l]}</b> {LABEL_HELP[l]}</span></li>)}
      {extra && <li><svg className="glyph" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="var(--ink-2)" strokeDasharray="2.5 2.5" /></svg><span><b>Dashed ring</b> found by following citations. Bigger marks are more cited.</span></li>}
    </ul>
  )
}

function focusDot(n: number) { setTimeout(() => (document.getElementById(`dot-${n}`) as any)?.focus(), 0) }

function DotShape({ label, r }: { label: string; r: number }) {
  const c = LCOLOR[label]
  switch (label) {
    case 'anticipates': return <circle r={r} fill={c} className="shape" />
    case 'partial': return <g className="shape"><circle r={r - 1} fill="var(--surface)" stroke={c} strokeWidth="2.4" /><path d={`M0 ${-r + 1}A${r - 1} ${r - 1} 0 000 ${r - 1}z`} fill={c} /></g>
    case 'related': return <circle r={r - 1} fill="var(--surface)" stroke={c} strokeWidth="2.6" className="shape" />
    default: return <circle r={Math.max(3, r * .45)} fill={c} opacity=".6" className="shape" />
  }
}

/** One paper's evidence: each claim with its label and the verified quote. */
export function PaperEvidence({ p, n, claims, claim, total, onStep, hidden, onToggle }: {
  p: any; n: number; claims: any[]; claim: string; total: number; onStep: (n: number) => void; hidden: boolean; onToggle: (k: string) => void
}) {
  const claimText = (id: string) => claims.find((c) => c.id === id)?.text || id
  const js = p.judgements.filter((j: any) => !claim || j.claim_id === claim)
  const best = strongest(p, claim)
  return (
    <article className={`evidence${hidden ? ' is-hidden' : ''}`} aria-live="polite" aria-labelledby={`ev-${n}`}>
      <div className="ev-top">
        <span className={`ev-rank l-${best}`}>P{n}</span>
        <span className={`ev-best l-${best}`}><Glyph label={best} />{LABEL_TEXT[best]}{claim ? ` for ${claim}` : ''}</span>
        <div className="ev-nav" role="group" aria-label="Move between papers">
          <button className="small" disabled={n <= 1} onClick={() => onStep(n - 1)} aria-label="Previous paper">‹</button>
          <span className="small muted mono">{n}/{total}</span>
          <button className="small" disabled={n >= total} onClick={() => onStep(n + 1)} aria-label="Next paper">›</button>
        </div>
      </div>
      <h3 id={`ev-${n}`}>{p.url ? <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a> : p.title}</h3>
      <p className="ev-meta">
        <span>{p.authors.slice(0, 3).join(', ')}{p.authors.length > 3 ? ' et al.' : ''}</span>
        <span>{p.year || 'year unknown'}</span><span>{p.source}</span>
        {p.citations != null && <span>{p.citations} citations</span>}
        <span>{p.has_full_text ? 'full text read' : 'abstract only'}</span>
        {p.via_citations && <span className="via-chip">found via citations</span>}
      </p>
      <div className="ev-hide">
        <HideButton p={p} hidden={hidden} onToggle={onToggle} />
        <span className="small muted">{hidden ? 'Not counted in the overlap above. The saved report is unchanged.' : 'Not really prior work, or your own paper? Hide it to see the overlap without it.'}</span>
      </div>
      <ol className="ev-claims">
        {js.map((j: any) => (
          <li key={j.claim_id} className={`l-${j.label}`}>
            <div className="ev-claimhead"><Glyph label={j.label} /><strong>{LABEL_TEXT[j.label]}</strong><span className="cid">{j.claim_id}</span></div>
            <p className="ev-ctext">{claimText(j.claim_id)}</p>
            {j.label === 'unsupported'
              ? <p className="small muted">The model said “{LABEL_TEXT[j.raw_label]?.toLowerCase()}”, but its quote is not in the paper text, so it counts as no evidence.</p>
              : j.quote_verified ? <blockquote className="quote"><q>{j.quote}</q><span className="src">Verified word for word in the {j.basis === 'full_text' ? 'full text' : 'abstract'}</span></blockquote> : null}
          </li>))}
      </ol>
    </article>
  )
}

/** Claims × papers grid with a cross-hair: point at a cell to light its row and column. */
export function Heatmap({ claims, papers, onPick, claim, setClaim, hidden }: {
  claims: any[]; papers: any[]; onPick: (n: number) => void; claim: string; setClaim: (c: string) => void; hidden: Set<string>
}) {
  const [hr, setHr] = useState(''), [hc, setHc] = useState(-1)
  const [all, setAll] = useState(false)
  const cols = all ? papers : papers.slice(0, 16)
  const label = (p: any, cid: string) => p.judgements.find((j: any) => j.claim_id === cid)?.label || 'unrelated'
  return (
    <>
      <div className="tablewrap heatwrap scrolly" onMouseLeave={() => { setHr(''); setHc(-1) }} tabIndex={0} aria-label="Claims by papers grid; scrolls sideways">
        <table className="heat">
          <caption className="sr">Each cell is one paper judged against one claim</caption>
          <thead><tr><th scope="col">Claim</th>{cols.map((p, i) => <th key={p.key} scope="col" className={`${hc === i ? 'x' : ''}${hidden.has(p.key) ? ' off' : ''}`} title={p.title}>P{i + 1}</th>)}</tr></thead>
          <tbody>
            {claims.map((c) => (
              <tr key={c.id} className={hr === c.id ? 'x' : ''}>
                <th scope="row"><button className={`rowbtn${claim === c.id ? ' on' : ''}`} aria-pressed={claim === c.id} onClick={() => setClaim(claim === c.id ? '' : c.id)} title={c.text}>
                  <b>{c.id}</b> <span>{c.text.length > 64 ? c.text.slice(0, 62) + '…' : c.text}</span></button></th>
                {cols.map((p, i) => {
                  const l = label(p, c.id), off = hidden.has(p.key)
                  return (
                    <td key={p.key} className={`cell l-${l}${hc === i ? ' x' : ''}${off ? ' off' : ''}`} onMouseEnter={() => { setHr(c.id); setHc(i) }}>
                      <button onClick={() => onPick(i + 1)} onFocus={() => { setHr(c.id); setHc(i) }} title={`P${i + 1} ${p.title}: ${LABEL_TEXT[l]}${off ? ' (hidden)' : ''}`}>
                        <Glyph label={l} /><span className="sr">{c.id}, P{i + 1}: {LABEL_TEXT[l]}{off ? ', hidden from the score' : ''}. Open the evidence.</span>
                      </button>
                    </td>)
                })}
              </tr>))}
          </tbody>
        </table>
      </div>
      {papers.length > 16 && <button type="button" className="small" onClick={() => setAll(!all)}>{all ? 'Show the first 16 papers' : `Show all ${papers.length} papers`}</button>}
    </>
  )
}

/** The list of claims: the report's main navigation. A scrolling sidebar on wide screens, a dropdown on narrow ones.
 *  Shows each claim's overlap, and what it would be with hidden papers left out. */
export function ClaimNav({ claims, claim, setClaim, per, base }: {
  claims: any[]; claim: string; setClaim: (c: string) => void; per: Record<string, number>; base: Record<string, number>
}) {
  const i = claims.findIndex((c) => c.id === claim)
  const step = (d: number) => {
    const n = i + d
    setClaim(n < 0 || n >= claims.length ? '' : claims[n].id)
  }
  return (
    <nav className="claimnav" aria-label="Claims">
      <div className="cn-head">
        <h2 className="cn-title">Claims <span className="count">{claims.length}</span></h2>
        <div className="cn-step" role="group" aria-label="Step through claims">
          <button type="button" className="small" onClick={() => step(-1)} aria-label="Previous claim" disabled={claim === ''}>‹</button>
          <button type="button" className="small" onClick={() => step(1)} aria-label="Next claim" disabled={i === claims.length - 1}>›</button>
        </div>
      </div>
      <label className="sr" htmlFor="claimpick">Show evidence for</label>
      <select id="claimpick" className="cn-select" value={claim} onChange={(e) => setClaim(e.target.value)}>
        <option value="">All claims</option>
        {claims.map((c) => <option key={c.id} value={c.id}>{c.id} · {Math.round((per[c.id] ?? 0) * 100)}% · {c.text.slice(0, 70)}</option>)}
      </select>
      <ul className="cn-list scrolly">
        <li><button type="button" className={`cn-item all${claim === '' ? ' on' : ''}`} aria-pressed={claim === ''} onClick={() => setClaim('')}>
          <span className="cn-row"><b>All claims</b></span><span className="cn-text">Every claim together; the map shows each paper’s strongest match.</span></button></li>
        {claims.map((c) => {
          const v = per[c.id] ?? 0, was = base[c.id] ?? 0, lv = level(v)
          return (
            <li key={c.id}>
              <button type="button" className={`cn-item lv-${lv}${claim === c.id ? ' on' : ''}`} aria-pressed={claim === c.id} onClick={() => setClaim(claim === c.id ? '' : c.id)}>
                <span className="cn-row"><b className="mono">{c.id}</b><span className="cn-kind">{KIND_LABEL[c.kind]}</span>
                  <span className="cn-pct mono">{was !== v && <s>{Math.round(was * 100)}%</s>}{Math.round(v * 100)}%</span></span>
                <span className="cn-text">{c.text}</span>
                <span className="cn-bar" aria-hidden="true"><i style={{ width: `${Math.round(v * 100)}%` }} /></span>
                <span className="cn-level">{LEVEL_TEXT[lv]}</span>
              </button>
            </li>)
        })}
      </ul>
    </nav>
  )
}
