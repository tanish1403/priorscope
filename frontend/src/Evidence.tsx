import { KeyboardEvent, useMemo, useState } from 'react'
import { Glyph, KIND_LABEL, LABEL_TEXT } from './ui'

export const RANK: Record<string, number> = { anticipates: 3, partial: 2, related: 1, unrelated: 0, unsupported: 0 }
export const LCOLOR: Record<string, string> = { anticipates: 'var(--hit)', partial: 'var(--part)', related: 'var(--rel)', unrelated: 'var(--ink-2)', unsupported: 'var(--ink-2)' }

/** The strongest label a paper earned, for one claim or across all of them. */
export function strongest(p: any, claim = ''): string {
  let best = 'unrelated'
  for (const j of p.judgements) if ((!claim || j.claim_id === claim) && RANK[j.label] > RANK[best]) best = j.label
  return best
}

/** Your idea at the centre, papers around it. Closer = more relevant to the idea; shape and colour = the
 *  strongest verified label; size = citations; a dashed ring = found by following citations. */
export function Orbit({ papers, claim, selected, onSelect }: { papers: any[]; claim: string; selected: number; onSelect: (n: number) => void }) {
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
      <svg viewBox="0 0 520 520" role="group" aria-label={`Evidence map: ${papers.length} judged papers around your idea. Use the arrow keys to move between papers.`}>
        <defs>
          <radialGradient id="core" cx="50%" cy="45%" r="60%"><stop offset="0" stopColor="#b02fd9" /><stop offset=".55" stopColor="#5b2ee6" /><stop offset="1" stopColor="#2b1a6b" /></radialGradient>
          <radialGradient id="halo"><stop offset="0" stopColor="var(--action)" stopOpacity=".22" /><stop offset="1" stopColor="var(--action)" stopOpacity="0" /></radialGradient>
        </defs>
        <circle cx="260" cy="260" r="250" fill="url(#halo)" />
        {[90, 160, 230].map((r, i) => <circle key={r} cx="260" cy="260" r={r} className="ring" strokeDasharray={i === 2 ? '2 6' : undefined} />)}
        <text x="260" y="356" className="ringlabel" textAnchor="middle" dy="10">closest</text>
        <text x="260" y="496" className="ringlabel" textAnchor="middle" dy="10">further away</text>
        {sel && <line x1="260" y1="260" x2={sel.x} y2={sel.y} className="tether" />}
        <circle cx="260" cy="260" r="38" fill="url(#core)" className="core" />
        <text x="260" y="257" textAnchor="middle" className="corelabel">Your</text>
        <text x="260" y="273" textAnchor="middle" className="corelabel">idea</text>
        {pts.map((q) => {
          const dim = claim && q.label === 'unrelated'
          return (
            <g key={q.p.key} id={`dot-${q.n}`} className={`dot${q.n === selected ? ' on' : ''}${dim ? ' dim' : ''}`} transform={`translate(${q.x} ${q.y})`}
              tabIndex={q.n === (selected || 1) ? 0 : -1} role="button" aria-pressed={q.n === selected}
              aria-label={`P${q.n}: ${q.p.title}. ${LABEL_TEXT[q.label]}${claim ? ` for ${claim}` : ''}.${q.p.via_citations ? ' Found by following citations.' : ''}`}
              onClick={() => onSelect(q.n)} onKeyDown={(e) => key(e, q.n)} onMouseEnter={() => setHover(q.n)} onMouseLeave={() => setHover(-1)}
              style={{ ['--d' as any]: `${q.n * 18}ms` }}>
              <circle r={q.size + 9} className="hit" />
              {q.p.via_citations && <circle r={q.size + 4.5} className="via" />}
              <DotShape label={q.label} r={q.size} />
              {q.n <= 5 && <text y={-q.size - 6} textAnchor="middle" className="dotnum">P{q.n}</text>}
            </g>
          )
        })}
      </svg>
      {hv && (
        <div className="orbit-tip" style={{ left: `${(hv.x / 520) * 100}%`, top: `${(hv.y / 520) * 100}%` }} aria-hidden="true">
          <strong>P{hv.n}</strong> {hv.p.title.length > 90 ? hv.p.title.slice(0, 88) + '…' : hv.p.title}
          <span>{LABEL_TEXT[hv.label]} · {hv.p.year || 'year unknown'}{hv.p.citations != null ? ` · ${hv.p.citations} citations` : ''}</span>
        </div>
      )}
      <ul className="legend orbit-legend" aria-label="Legend">
        {(['anticipates', 'partial', 'related', 'unrelated'] as const).map((l) => <li key={l}><Glyph label={l} />{LABEL_TEXT[l]}</li>)}
        <li><svg className="glyph" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="7" fill="none" stroke="var(--ink-2)" strokeDasharray="2.5 2.5" /></svg>Found via citations</li>
      </ul>
    </div>
  )
}

function focusDot(n: number) { setTimeout(() => (document.getElementById(`dot-${n}`) as any)?.focus(), 0) }

function DotShape({ label, r }: { label: string; r: number }) {
  const c = LCOLOR[label]
  switch (label) {
    case 'anticipates': return <circle r={r} fill={c} className="shape" />
    case 'partial': return <g className="shape"><circle r={r - 1} fill="var(--surface)" stroke={c} strokeWidth="2.4" /><path d={`M0 ${-r + 1}A${r - 1} ${r - 1} 0 000 ${r - 1}z`} fill={c} /></g>
    case 'related': return <circle r={r - 1} fill="var(--surface)" stroke={c} strokeWidth="2.6" className="shape" />
    default: return <circle r={Math.max(3, r * .45)} fill={c} opacity=".5" className="shape" />
  }
}

/** One paper's evidence: each claim with its label and the verified quote. */
export function PaperEvidence({ p, n, claims, claim, total, onStep }: { p: any; n: number; claims: any[]; claim: string; total: number; onStep: (n: number) => void }) {
  const claimText = (id: string) => claims.find((c) => c.id === id)?.text || id
  const js = p.judgements.filter((j: any) => !claim || j.claim_id === claim)
  const best = strongest(p, claim)
  return (
    <article className="evidence" aria-live="polite" aria-labelledby={`ev-${n}`}>
      <div className="ev-top">
        <span className={`ev-rank l-${best}`}>P{n}</span>
        <div className="ev-nav" role="group" aria-label="Move between papers">
          <button className="small" disabled={n <= 1} onClick={() => onStep(n - 1)} aria-label="Previous paper">‹</button>
          <span className="small muted">{n} of {total}</span>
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
      <ol className="ev-claims">
        {js.map((j: any) => (
          <li key={j.claim_id} className={`l-${j.label}`}>
            <div className="ev-claimhead"><Glyph label={j.label} /><strong>{LABEL_TEXT[j.label]}</strong><span className="muted small">{j.claim_id}: {claimText(j.claim_id)}</span></div>
            {j.label === 'unsupported'
              ? <p className="small muted">The model said “{LABEL_TEXT[j.raw_label]?.toLowerCase()}”, but its quote is not in the paper text, so it counts as no evidence.</p>
              : j.quote_verified ? <blockquote className="quote"><q>{j.quote}</q><span className="src">Verified in the {j.basis === 'full_text' ? 'full text' : 'abstract'}</span></blockquote> : null}
          </li>))}
      </ol>
    </article>
  )
}

/** Claims × papers heat grid with a cross-hair: point at a cell to light its row and column. */
export function Heatmap({ claims, papers, onPick, claim, setClaim }: { claims: any[]; papers: any[]; onPick: (n: number) => void; claim: string; setClaim: (c: string) => void }) {
  const [hr, setHr] = useState(''), [hc, setHc] = useState(-1)
  const cols = papers.slice(0, 16)
  const label = (p: any, cid: string) => p.judgements.find((j: any) => j.claim_id === cid)?.label || 'unrelated'
  return (
    <div className="tablewrap heatwrap" onMouseLeave={() => { setHr(''); setHc(-1) }}>
      <table className="heat">
        <caption className="sr">Each cell is one paper judged against one claim</caption>
        <thead><tr><th scope="col">Claim</th>{cols.map((p, i) => <th key={p.key} scope="col" className={hc === i ? 'x' : ''} title={p.title}>P{i + 1}</th>)}</tr></thead>
        <tbody>
          {claims.map((c) => (
            <tr key={c.id} className={hr === c.id ? 'x' : ''}>
              <th scope="row"><button className={`rowbtn${claim === c.id ? ' on' : ''}`} aria-pressed={claim === c.id} onClick={() => setClaim(claim === c.id ? '' : c.id)}>
                <b>{c.id}</b> <span>{c.text.length > 64 ? c.text.slice(0, 62) + '…' : c.text}</span></button></th>
              {cols.map((p, i) => {
                const l = label(p, c.id)
                return (
                  <td key={p.key} className={`cell l-${l}${hc === i ? ' x' : ''}`} onMouseEnter={() => { setHr(c.id); setHc(i) }}>
                    <button onClick={() => onPick(i + 1)} onFocus={() => { setHr(c.id); setHc(i) }} title={`${p.title}: ${LABEL_TEXT[l]}`}>
                      <Glyph label={l} /><span className="sr">{c.id}, P{i + 1}: {LABEL_TEXT[l]}. Open the evidence.</span>
                    </button>
                  </td>)
              })}
            </tr>))}
        </tbody>
      </table>
    </div>
  )
}

export function ClaimChips({ claims, claim, setClaim }: { claims: any[]; claim: string; setClaim: (c: string) => void }) {
  return (
    <div className="claimchips" role="group" aria-label="Focus on one claim">
      <button className={`cchip all${claim === '' ? ' on' : ''}`} aria-pressed={claim === ''} onClick={() => setClaim('')}>All claims</button>
      {claims.map((c) => {
        const pct = Math.round((c.overlap || 0) * 100)
        return (
          <button key={c.id} className={`cchip${claim === c.id ? ' on' : ''}`} aria-pressed={claim === c.id} onClick={() => setClaim(claim === c.id ? '' : c.id)}>
            <span className="cc-top"><b>{c.id}</b><span className="cc-kind">{KIND_LABEL[c.kind]}</span><span className="cc-pct">{pct}%</span></span>
            <span className="cc-text">{c.text}</span>
            <span className="cc-bar" aria-hidden="true"><i style={{ width: `${pct}%` }} /></span>
            <span className="sr">{pct} percent overlap with earlier work</span>
          </button>)
      })}
    </div>
  )
}
