import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { del, fmtDate, get, post, useLoad, usePoll } from '../api'
import { Alternatives, Benchmarks, RelatedWork } from './Advice'
import { Badge, Confirm, Err, Gauge, Glyph, LABEL_KIND, LABEL_TEXT, Loading, Meter, Note, Pipeline, ProjectCrumbs, VERDICT_COLOR, VERDICT_TITLE, KIND_LABEL, useAction, useProject, useTitle } from '../ui'

function expansionText(ex: any): string {
  if (ex.status === 'off') return 'Citation expansion was off for this check.'
  if (ex.status.startsWith('skipped')) return `Citation expansion ${ex.status}.`
  const s = ex.seeds.length, n = ex.papers_added
  const failed = ex.status.startsWith('partial') ? ` Some requests failed (${ex.status.slice('partial: '.length)}).` : ''
  return `Citation expansion: followed the references and citations of the ${s} closest paper${s === 1 ? '' : 's'} on Semantic Scholar and found ${n} more paper${n === 1 ? '' : 's'}; ${ex.papers_judged} of them ${ex.papers_judged === 1 ? 'was' : 'were'} judged.${failed}`
}

function Paper({ p, n, claims, filter, hl }: { p: any; n: number; claims: any[]; filter: string; hl: boolean }) {
  const js = p.judgements.filter((j: any) => !filter || j.claim_id === filter)
  const shown = js.filter((j: any) => j.label !== 'unrelated')
  const claimText = (id: string) => claims.find((c) => c.id === id)?.text || id
  return (
    <article className={`paper${hl ? ' hl' : ''}`} id={`paper-${n}`}>
      <span className="rank" aria-hidden="true">P{n}</span>
      <div>
        <h3>{p.url ? <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a> : p.title}</h3>
        <p className="small muted" style={{ margin: '.2rem 0' }}>
          {p.authors.join(', ')}{p.authors.length >= 6 ? ' et al.' : ''}, {p.year || 'year unknown'}, from {p.source}
          {p.citations != null && <>, {p.citations} citations</>}, {p.has_full_text ? 'full text read' : 'abstract only'}
          {p.via_citations && <>, found by following citations</>}
        </p>
        {shown.length === 0 && <p className="small muted">Nothing relevant to {filter ? `claim ${filter}` : 'any claim'} in this paper.</p>}
        {shown.map((j: any) => (
          <div key={j.claim_id} className="claimline">
            <Badge kind={LABEL_KIND[j.label]}>{j.claim_id}: {LABEL_TEXT[j.label]}</Badge>{' '}
            <span className="ct">{claimText(j.claim_id)}</span>
            {j.label === 'unsupported' ? (
              <p className="small muted" style={{ margin: '.3rem 0' }}>The model said “{LABEL_TEXT[j.raw_label]?.toLowerCase()}” but its quote could not be found in the paper text, so the claim was discarded and counts as no evidence.</p>
            ) : j.quote_verified ? (
              <blockquote className="quote"><q>{j.quote}</q><span className="src"><Badge kind="ok">Verified in the {j.basis === 'full_text' ? 'full text' : 'abstract'}</Badge></span></blockquote>
            ) : null}
          </div>
        ))}
      </div>
    </article>
  )
}

function Matrix({ claims, papers, filter, setFilter, onPick }: { claims: any[]; papers: any[]; filter: string; setFilter: (s: string) => void; onPick: (n: number) => void }) {
  const cols = papers.slice(0, 8)
  const label = (p: any, cid: string) => p.judgements.find((j: any) => j.claim_id === cid)?.label
  return (
    <section className="card" aria-labelledby="mx">
      <h2 id="mx" className="sub">Where your claims meet earlier work</h2>
      <p className="hint">Each cell is one paper judged against one claim. Select a cell to jump to the evidence.</p>
      <div className="tablewrap">
        <table className="matrix">
          <thead><tr><th scope="col" style={{ textAlign: 'left' }}>Claim</th>{cols.map((_, i) => <th key={i} scope="col">P{i + 1}</th>)}</tr></thead>
          <tbody>
            {claims.map((c) => (
              <tr key={c.id}>
                <th scope="row" className="row"><strong>{c.id}</strong> <span className="small">{c.text.length > 70 ? c.text.slice(0, 68) + '…' : c.text}</span></th>
                {cols.map((p, i) => {
                  const l = label(p, c.id)
                  return (
                    <td key={p.key}>
                      <button aria-pressed={filter === c.id} title={`${p.title}`} onClick={() => { setFilter(c.id); onPick(i + 1) }}>
                        <Glyph label={l} /><span className="sr">{c.id} and paper {i + 1}: {l ? LABEL_TEXT[l] : 'not judged'}</span>
                      </button>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="legend" aria-label="Legend">
        {(['anticipates', 'partial', 'related', 'unrelated', 'unsupported'] as const).map((l) => <li key={l}><Glyph label={l} />{LABEL_TEXT[l]}</li>)}
      </ul>
    </section>
  )
}

export default function ReportPage({ pid }: { pid: string }) {
  const { rid = '' } = useParams()
  const nav = useNavigate()
  const { data: rep, error, reload } = useLoad(() => get(`/api/projects/${pid}/reports/${rid}`), [pid, rid])
  const [filter, setFilter] = useState('')
  const [hlPaper, setHlPaper] = useState(0)
  const [log, setLog] = useState<any[] | null>(null)
  const [confirm, setConfirm] = useState(false)
  const a = useAction(), s = useAction()
  const active = rep && (rep.status === 'queued' || rep.status === 'running')
  usePoll(reload, 1500, !!active)
  const proj = useProject()
  useTitle(rep && (rep.idea ? `Report on ${rep.idea.title}` : `Report ${rid}`), proj.name)
  if (error) return <Err msg={error} />
  if (!rep) return <Loading what="Loading report" />
  const res = rep.result || {}
  const claims: any[] = res.claims || []
  const base = `/api/projects/${pid}/reports/${rid}`

  return (
    <>
      <ProjectCrumbs tail={[...(rep.idea ? [{ to: `/p/${pid}/idea/${rep.idea.id}`, label: rep.idea.title }] : []), { label: `Report ${rid}` }]} />
      <div className="topline">
        <h1 className="pagetitle" style={{ margin: 0 }}>{rep.idea ? <>{rep.idea.title} <span className="muted ver">version {rep.idea.version}</span></> : `Report ${rid}`}</h1>
        {rep.status === 'done' && (
          <div className="btngroup" role="group" aria-label="Download this report">
            <span className="btngroup-label" aria-hidden="true">Download</span>
            <a className="btn" href={`${base}/export?format=pdf`} download aria-label="Export PDF">PDF</a>
            <a className="btn" href={`${base}/export?format=md`} download aria-label="Export Markdown">Markdown</a>
            <a className="btn" href={`${base}/export?format=bibtex`} download aria-label="Export BibTeX">BibTeX</a>
          </div>
        )}
      </div>

      {active && (
        <div className="card" aria-live="polite">
          <Pipeline progress={rep.progress} status={rep.status} />
          <p style={{ margin: '.2rem 0' }}><Badge kind="info">{rep.status === 'queued' ? 'Queued' : 'Running'}</Badge> {rep.progress || 'Starting'}</p>
          <p className="hint">This can take several minutes on a local model. You can leave this page; the check keeps going.</p>
          <button onClick={() => a.run(async () => { await post(`${base}/cancel`); reload() })}>Cancel check</button>
        </div>
      )}
      {rep.status === 'failed' && (
        <Note kind="bad" title="This check failed.">{rep.error}
          <div className="row" style={{ marginTop: '.5rem' }}>
            <button className="primary" onClick={() => a.run(async () => { const r = await post(`${base}/retry`); nav(`/p/${pid}/report/${r.id}`) })}>Resume</button>
            <span className="small muted" style={{ marginLeft: '.5rem' }}>Papers already judged by the same model are kept and their quotes are checked again.</span>
          </div></Note>
      )}
      {rep.status === 'cancelled' && <Note kind="warn" title="Cancelled.">No result was produced. <button onClick={() => a.run(async () => { const r = await post(`${base}/retry`); nav(`/p/${pid}/report/${r.id}`) })}>Run again</button></Note>}
      <Err msg={a.error} />

      {rep.status === 'done' && (
        <>
          <section className="verdictcard" aria-labelledby="verdict">
            <Gauge value={res.overlap} color={VERDICT_COLOR[res.verdict]} />
            <div>
              <h2 id="verdict">{VERDICT_TITLE[res.verdict] || res.verdict.replace(/_/g, ' ')}</h2>
              <p className="statement">{res.statement}</p>
              <div>
                <strong>Confidence: </strong><span className="num" style={{ fontSize: '1.05rem' }}>{res.confidence.level}</span>
                <div className="seg" role="img" aria-label={`Confidence score ${Math.round(res.confidence.score * 100)} percent`}>
                  {Array.from({ length: 10 }, (_, i) => <i key={i} className={i < Math.round(res.confidence.score * 10) ? 'on' : ''} />)}
                </div>
                {res.confidence.reasons.length > 0
                  ? <><span className="small"><strong>Why not higher:</strong></span><ul className="why">{res.confidence.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul></>
                  : <p className="small muted" style={{ margin: 0 }}>Coverage was broad on every measure we track.</p>}
              </div>
              <div className="verdictfacts">
                <div><span className="num">{res.coverage.papers_judged}</span><span className="l">papers judged</span></div>
                <div><span className="num">{res.coverage.full_text_papers}</span><span className="l">read in full</span></div>
                <div><span className="num">{Object.values(res.source_status).filter((x) => x === 'ok').length}/{Object.keys(res.source_status).length}</span><span className="l">sources answered</span></div>
                <div><span className="num">{res.coverage.quotes_verified}/{res.coverage.quotes_total}</span><span className="l">quotes verified</span></div>
              </div>
            </div>
          </section>
          <p className="hint" style={{ margin: '0 0 .6rem' }}>Confidence says how far a “nothing found” result can be trusted. It is computed from how many papers were judged, how many had full text, how many sources answered and how many model quotes checked out. It is not a probability that the idea is new.</p>

          {claims.length > 0 && res.papers.length > 0 && (
            <Matrix claims={claims} papers={res.papers} filter={filter} setFilter={setFilter}
              onPick={(n) => { setHlPaper(n); document.getElementById(`paper-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }} />
          )}

          <div className="two">
            <section aria-labelledby="cl">
              <h2 id="cl" className="sub">Claims ({claims.length})</h2>
              <p className="hint">Select a claim to see only the papers that matter for it.</p>
              <button className="claimbtn" aria-pressed={filter === ''} onClick={() => setFilter('')}>All claims</button>
              {claims.map((c) => (
                <button key={c.id} className="claimbtn" aria-pressed={filter === c.id} onClick={() => setFilter(filter === c.id ? '' : c.id)}>
                  <strong>{c.id}</strong> · {KIND_LABEL[c.kind]}<br /><span className="small">{c.text}</span>
                  <Meter value={c.overlap} label={`Overlap of ${c.id} with earlier work`} />
                </button>
              ))}
            </section>
            <section aria-labelledby="cp" aria-live="polite">
              <h2 id="cp" className="sub">Closest papers</h2>
              {res.papers.map((p: any, i: number) => ({ p, n: i + 1 })).filter(({ p }: any) => p.weight > 0 || !filter).slice(0, 12).map(({ p, n }: any) => <Paper key={p.key} p={p} n={n} claims={claims} filter={filter} hl={hlPaper === n} />)}
              {res.papers.length === 0 && <p className="muted">No paper could be judged.</p>}
            </section>
          </div>

          <Alternatives pid={pid} rid={rid} res={res} reload={reload} />
          <Benchmarks pid={pid} rid={rid} res={res} reload={reload} />
          <RelatedWork pid={pid} rid={rid} res={res} reload={reload} />
          {rep.idea && <p className="hint">Have results from your own experiments? Add them under <Link to={`/p/${pid}/idea/${rep.idea.id}#res-h`}>Your results</Link> on the idea page for a review against these papers.</p>}

          <section className="card" aria-labelledby="srch">
            <h2 id="srch" className="sub">What was searched</h2>
            <p className="small">{res.coverage.queries_run} queries across {Object.keys(res.source_status).length} sources, {fmtDate(rep.repro?.run_at)}. Found {res.coverage.papers_found} papers; judged {res.coverage.papers_judged}; {res.coverage.full_text_papers} with full text.</p>
            {res.expansion && <p className="small">{expansionText(res.expansion)}</p>}
            <ul>{Object.entries(res.source_status).map(([n, st]) => <li key={n}><strong>{n}</strong>: {st === 'ok' ? <Badge kind="ok">answered</Badge> : <Badge kind="bad">{String(st)}</Badge>}</li>)}</ul>
            <details><summary>Queries ({res.queries.length})</summary><ul>{res.queries.map((q: string) => <li key={q}>{q}</li>)}</ul></details>
            <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open && !log) get(`${base}/searches`).then(setLog) }}>
              <summary>Full search log</summary>
              {!log ? <Loading /> : <table><thead><tr><th>Source</th><th>Query</th><th>Results</th><th>Note</th></tr></thead><tbody>
                {log.map((l, i) => <tr key={i}><td>{l.source}</td><td>{l.query}</td><td>{l.n_results}</td><td>{l.error || (l.cached ? 'from cache' : '')}</td></tr>)}</tbody></table>}
            </details>
            {res.dropped_quotes > 0 && <Note kind="warn" title="Quotes dropped.">{res.dropped_quotes} quote{res.dropped_quotes === 1 ? '' : 's'} written by the model could not be found in the paper text and {res.dropped_quotes === 1 ? 'was' : 'were'} discarded.</Note>}
          </section>

          {res.coverage?.judgements_reused > 0 && <Note kind="info" title="Reused judgements.">{res.coverage.judgements_reused} paper(s) were not sent to the model again; their earlier judgements were reused (same model, prompts and claims) and every quote was verified again against the stored text.</Note>}
          <details className="card" style={{ marginTop: '.7rem' }}>
            <summary>How this was produced (reproducibility record)</summary>
            <pre>{JSON.stringify(rep.repro, null, 2)}</pre>
            <p className="hint">Overlap = mean over claims of the strongest verified label (anticipates 1.0, partial 0.5, related 0.15). Only labels backed by a verified quote count. Result overlap: {res.overlap}.</p>
          </details>
          <div className="row" style={{ marginTop: '.5rem' }}>
            <button onClick={() => a.run(async () => { const r = await post(`${base}/retry`); nav(`/p/${pid}/report/${r.id}`) })}>Re-check, reusing earlier judgements</button>
            <button onClick={() => a.run(async () => { const idea = rep.idea; const cfg = rep.repro?.config || {}
              const r = await post(`/api/projects/${pid}/ideas/${idea.id}/versions/${idea.version}/check`, { top_k: cfg.top_k || 20, fulltext_top: cfg.fulltext_top ?? 5, expand_seeds: cfg.expand_seeds ?? 3, expand_per_seed: cfg.expand_per_seed ?? 20 })
              nav(`/p/${pid}/report/${r.id}`) })}>Re-check from scratch</button>
            <button className="danger" onClick={() => setConfirm(true)}>Delete report</button>
          </div>
          <Confirm open={confirm} title="Delete this report?" danger confirmLabel="Delete" onCancel={() => setConfirm(false)}
            onConfirm={() => a.run(async () => { await del(base); nav(`/p/${pid}/history`) })}><p>The search log and judgements for this report are removed.</p></Confirm>
        </>
      )}
    </>
  )
}
