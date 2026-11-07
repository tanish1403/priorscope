import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { del, fmtDate, get, post, useLoad, usePoll } from '../api'
import { EvidenceMap, ExportMenu, LiveBar, copyText } from '../extras'
import { Badge, Confirm, Err, Gauge, Glyph, LABEL_KIND, LABEL_TEXT, Loading, Meter, Note, Pipeline, VERDICT_COLOR, VERDICT_TITLE, KIND_LABEL, useAction } from '../ui'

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
      <h3 id="mx">Where your claims meet earlier work</h3>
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

function CitePanel({ base, title }: { base: string; title: string }) {
  const { data, error, loading } = useLoad(() => get(`${base}/citations`), [base])
  const [off, setOff] = useState<Set<string>>(new Set()), [note, setNote] = useState('')
  if (loading) return <Loading />
  if (error || !data) return <Err msg={error} />
  const groups: [string, string, any[]][] = [
    ['must_cite', 'Cite and contrast', data.groups.must_cite], ['should_cite', 'Cite as related work', data.groups.should_cite],
    ['background', 'Background you may want', data.groups.background]]
  const keys: string[] = data.keys.filter((k: string) => !off.has(k))
  const url = (fmt: string) => `/api/bibliography?format=${fmt}&` + keys.map((k) => 'key=' + encodeURIComponent(k)).join('&')
  const flip = (k: string) => setOff((o) => { const n = new Set(o); n.has(k) ? n.delete(k) : n.add(k); return n })
  return (
    <section className="card" aria-labelledby="who">
      <h3 id="who">Who to cite</h3>
      <p className="hint">{data.note}</p>
      {data.keys.length === 0 && <p className="muted">No paper in this report is a strong citation candidate. Try <Link to={`/finder?q=${encodeURIComponent(title)}`}>Find papers</Link> for a wider search.</p>}
      {groups.filter(([, , items]) => items.length).map(([g, label, items]) => (
        <div key={g}>
          <h4 style={{ margin: '.9rem 0 .3rem' }}>{label} <span className="muted small">({items.length})</span></h4>
          <ul className="citelist">
            {items.map((x: any) => (
              <li key={x.key}>
                <label><input type="checkbox" checked={!off.has(x.key)} onChange={() => flip(x.key)} />
                  <span><strong>{x.title}</strong> <span className="muted">({x.year || 'n.d.'}{x.venue ? `, ${x.venue}` : ''})</span>
                    {x.top_venue && <> <Badge kind="ok">★ listed venue</Badge></>}
                    <br /><span className="small muted">{x.reason}</span></span></label>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {data.keys.length > 0 && (
        <div className="row" style={{ marginTop: '.8rem' }}>
          <button onClick={async () => { setNote((await copyText(url('bibtex'))) ? `Copied BibTeX for ${keys.length} papers.` : 'Could not copy. Use Download.'); setTimeout(() => setNote(''), 2500) }} disabled={!keys.length}>Copy BibTeX</button>
          {keys.length ? <a className="btn primary" href={url('bibtex')} download>Download .bib ({keys.length})</a> : null}
          {keys.length ? <ExportMenu label="Other formats" items={[{ label: 'RIS', href: url('ris') }, { label: 'CSL-JSON', href: url('csl') }, { label: 'Plain list', href: url('text') }]} /> : null}
          <Link className="btn" to={`/finder?q=${encodeURIComponent(title)}`}>Find more papers on this topic</Link>
        </div>
      )}
      <p role="status" className="small" style={{ minHeight: '1.2em' }}>{note}</p>
    </section>
  )
}

export default function ReportPage({ pid }: { pid: string }) {
  const { rid = '' } = useParams()
  const nav = useNavigate()
  const { data: rep, error, reload } = useLoad(() => get(`/api/projects/${pid}/reports/${rid}`), [pid, rid])
  const [filter, setFilter] = useState('')
  const [hlPaper, setHlPaper] = useState(0)
  const [view, setView] = useState<'matrix' | 'map'>('matrix')
  const [log, setLog] = useState<any[] | null>(null)
  const [confirm, setConfirm] = useState(false)
  const a = useAction(), s = useAction()
  const active = rep && (rep.status === 'queued' || rep.status === 'running')
  usePoll(reload, 1500, !!active)
  if (error) return <Err msg={error} />
  if (!rep) return <Loading what="Loading report" />
  const res = rep.result || {}
  const claims: any[] = res.claims || []
  const base = `/api/projects/${pid}/reports/${rid}`

  return (
    <>
      <p className="small"><Link to={rep.idea ? `/p/${pid}/idea/${rep.idea.id}` : `/p/${pid}`}>Back to idea</Link> /</p>
      <div className="topline">
        <h2 style={{ margin: 0 }}>{rep.idea ? `${rep.idea.title}, version ${rep.idea.version}` : `Report ${rid}`}</h2>
        {rep.status === 'done' && (
          <div className="row">
            <a className="btn" href={`${base}/export?format=md`} download>Export Markdown</a>
            <a className="btn" href={`${base}/export?format=bibtex`} download>Export BibTeX</a>
            <a className="btn" href={`${base}/export?format=pdf`} download>Export PDF</a>
            <ExportMenu items={[{ label: 'Shareable web page (.html)', href: `${base}/export?format=html` }, { label: 'References as RIS', href: `${base}/export?format=ris` }, { label: 'References as CSL-JSON', href: `${base}/export?format=csl` }, { label: 'Plain reference list', href: `${base}/export?format=text` }]} />
          </div>
        )}
      </div>

      {active && (
        <div className="card" aria-live="polite">
          <Pipeline progress={rep.progress} status={rep.status} />
          <p style={{ margin: '.2rem 0' }}><Badge kind="info">{rep.status === 'queued' ? 'Queued' : 'Running'}</Badge> {rep.progress || 'Starting'}</p>
          <LiveBar progress={rep.progress} active={active} />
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
              <h3 id="verdict">{VERDICT_TITLE[res.verdict] || res.verdict.replace(/_/g, ' ')}</h3>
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
            <>
              <div className="viewtoggle" role="group" aria-label="How to see claims and papers">
                <button aria-pressed={view === 'matrix'} onClick={() => setView('matrix')}>Matrix</button>
                <button aria-pressed={view === 'map'} onClick={() => setView('map')}>Map</button>
                {filter && <button onClick={() => setFilter('')}>Showing {filter} only. Show all claims</button>}
              </div>
              {view === 'matrix'
                ? <Matrix claims={claims} papers={res.papers} filter={filter} setFilter={setFilter}
                    onPick={(n) => { setHlPaper(n); document.getElementById(`paper-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }} />
                : <section className="card" aria-labelledby="mp"><h3 id="mp">Map of claims and closest papers</h3>
                    <p className="hint">Hover or focus a claim or paper to follow its lines. Select a paper to jump to its evidence, or a claim to filter. The Matrix view shows the same facts as a table.</p>
                    <EvidenceMap claims={claims} papers={res.papers} filter={filter} onClaim={(id) => setFilter(filter === id ? '' : id)}
                      onPaper={(n) => { setHlPaper(n); document.getElementById(`paper-${n}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }) }} /></section>}
            </>
          )}
          <CitePanel base={base} title={rep.idea?.title || ''} />

          <div className="two">
            <section aria-labelledby="cl">
              <h3 id="cl">Claims ({claims.length})</h3>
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
              <h3 id="cp">Closest papers</h3>
              {res.papers.map((p: any, i: number) => ({ p, n: i + 1 })).filter(({ p }: any) => p.weight > 0 || !filter).slice(0, 12).map(({ p, n }: any) => <Paper key={p.key} p={p} n={n} claims={claims} filter={filter} hl={hlPaper === n} />)}
              {res.papers.length === 0 && <p className="muted">No paper could be judged.</p>}
            </section>
          </div>

          <section className="card" aria-labelledby="srch">
            <h3 id="srch">What was searched</h3>
            <p className="small">{res.coverage.queries_run} queries across {Object.keys(res.source_status).length} sources, {fmtDate(rep.repro?.run_at)}. Found {res.coverage.papers_found} papers; judged {res.coverage.papers_judged}; {res.coverage.full_text_papers} with full text.</p>
            <ul>{Object.entries(res.source_status).map(([n, st]) => <li key={n}><strong>{n}</strong>: {st === 'ok' ? <Badge kind="ok">answered</Badge> : <Badge kind="bad">{String(st)}</Badge>}</li>)}</ul>
            <details><summary>Queries ({res.queries.length})</summary><ul>{res.queries.map((q: string) => <li key={q}>{q}</li>)}</ul></details>
            <details onToggle={(e) => { if ((e.target as HTMLDetailsElement).open && !log) get(`${base}/searches`).then(setLog) }}>
              <summary>Full search log</summary>
              {!log ? <Loading /> : <table><thead><tr><th>Source</th><th>Query</th><th>Results</th><th>Note</th></tr></thead><tbody>
                {log.map((l, i) => <tr key={i}><td>{l.source}</td><td>{l.query}</td><td>{l.n_results}</td><td>{l.error || (l.cached ? 'from cache' : '')}</td></tr>)}</tbody></table>}
            </details>
            {res.dropped_quotes > 0 && <Note kind="warn" title="Quotes dropped.">{res.dropped_quotes} quote{res.dropped_quotes === 1 ? '' : 's'} written by the model could not be found in the paper text and {res.dropped_quotes === 1 ? 'was' : 'were'} discarded.</Note>}
          </section>

          <section className="card" aria-labelledby="sug">
            <h3 id="sug">Ways to make it more novel</h3>
            {!res.suggestions ? (
              <>
                <p className="hint">The model reads your idea and the closest verified quotes and proposes differentiators and a first experiment. These are suggestions, not findings.</p>
                <button disabled={s.busy} onClick={() => s.run(async () => { await post(`${base}/suggest`); reload() })}>{s.busy ? 'Asking the model…' : 'Suggest differentiators'}</button>
                <Err msg={s.error} />
              </>
            ) : (
              <>
                <Note kind="warn">{res.suggestions.label}</Note>
                <ul>{res.suggestions.differentiators.map((d: any, i: number) => <li key={i}><strong>{d.idea}.</strong> {d.why}</li>)}</ul>
                <p><strong>First experiment:</strong> {res.suggestions.first_experiment}</p>
              </>
            )}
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
              const r = await post(`/api/projects/${pid}/ideas/${idea.id}/versions/${idea.version}/check`, { top_k: cfg.top_k || 20, fulltext_top: cfg.fulltext_top ?? 5 })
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
