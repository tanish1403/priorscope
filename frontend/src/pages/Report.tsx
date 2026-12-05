import { useEffect, useMemo, useState } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { del, fmtDate, get, post, useLoad, usePoll } from '../api'
import { ClaimNav, Heatmap, HideButton, Legend, Orbit, PaperEvidence, RANK, strongest } from '../Evidence'
import { Score, score, useHidden } from '../whatif'
import { Alternatives, Benchmarks, RelatedWork } from './Advice'
import { ExportMenu, LiveBar, copyText } from '../extras'
import { Badge, Confirm, Err, Gauge, Glyph, LABEL_TEXT, Loading, Note, Pipeline, ProjectCrumbs, VERDICT_COLOR, VERDICT_TITLE, useAction, useProject, useTitle } from '../ui'

function expansionText(ex: any): string {
  if (ex.status === 'off') return 'Citation expansion was off for this check.'
  if (ex.status.startsWith('skipped')) return `Citation expansion ${ex.status}.`
  const s = ex.seeds.length, n = ex.papers_added
  const failed = ex.status.startsWith('partial') ? ` Some requests failed (${ex.status.slice('partial: '.length)}).` : ''
  return `Citation expansion: followed the references and citations of the ${s} closest paper${s === 1 ? '' : 's'} on Semantic Scholar and found ${n} more paper${n === 1 ? '' : 's'}; ${ex.papers_judged} of them ${ex.papers_judged === 1 ? 'was' : 'were'} judged.${failed}`
}

const TABS = [
  { id: 'overview', label: 'Evidence map' }, { id: 'papers', label: 'Papers' }, { id: 'matrix', label: 'Claims × papers' },
  { id: 'cite', label: 'Who to cite' }, { id: 'help', label: 'Next steps' }, { id: 'search', label: 'How it was searched' }] as const
type Tab = typeof TABS[number]['id']

/** What a verdict means for the person reading it, in one plain sentence. */
const VERDICT_MEANING: Record<string, string> = {
  likely_anticipated: 'At least one of your claims is already fully done in an earlier paper, and most of the idea overlaps with published work.',
  partly_anticipated: 'Some of your claims are already done in earlier papers; other parts look less covered.',
  partial_overlap_found: 'Earlier papers do parts of what you describe, but none does a whole claim.',
  no_anticipating_evidence_found: 'The papers judged only touch the same area. This is not proof that the idea is new: it depends on how thorough the search was.',
  inconclusive: 'No paper could be judged, so there is nothing to compare against.',
}

function Hero({ res, now, hiddenCount, onReset }: { res: any; now: Score; hiddenCount: number; onReset: () => void }) {
  const conf = res.confidence
  const segs = Math.round(conf.score * 10)
  const okSources = Object.values(res.source_status).filter((x) => x === 'ok').length
  const v = hiddenCount ? now.verdict : res.verdict
  const ov = hiddenCount ? now.overlap : res.overlap
  return (
    <section className={`vhero${hiddenCount ? ' whatif' : ''}`} aria-labelledby="verdict" style={{ ['--v' as any]: VERDICT_COLOR[v] }}>
      <div className="vh-dial"><Gauge value={ov} color={VERDICT_COLOR[v]} /></div>
      <div className="vh-body">
        {hiddenCount > 0 && (
          <p className="vh-whatif" role="status">
            <b>What-if:</b> {hiddenCount} paper{hiddenCount === 1 ? '' : 's'} hidden. Overlap <s>{Math.round(res.overlap * 100)}%</s> → <b>{Math.round(ov * 100)}%</b>.
            <button type="button" className="small" onClick={onReset}>Count all papers again</button>
          </p>)}
        <p className="vh-kicker">Verdict</p>
        <h2 id="verdict">{VERDICT_TITLE[v] || v.replace(/_/g, ' ')}</h2>
        <p className="vh-meaning">{VERDICT_MEANING[v]}</p>
        <details className="vh-explain"><summary>How the {Math.round(ov * 100)}% is worked out</summary>
          <p>Each claim gets the score of the strongest paper against it: <b>Anticipates</b> 100%, <b>Partial overlap</b> 50%, <b>Related only</b> 15%, nothing else 0%. The overlap is the average over your claims. A label only counts when the paper’s quote was found word for word in its text.</p>
          <p className="muted small">{res.statement}</p>
        </details>
        <div className={`vh-conf c-${conf.level}`}>
          <span className="vh-conf-l">Search confidence <b>{conf.level}</b></span>
          <span className="seg" role="img" aria-label={`Confidence score ${Math.round(conf.score * 100)} percent`}>
            {Array.from({ length: 10 }, (_, i) => <i key={i} className={i < segs ? 'on' : ''} style={{ ['--i' as any]: i }} />)}
          </span>
          {conf.reasons.length > 0
            ? <details className="why-d"><summary>Why not higher</summary><ul className="why">{conf.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul></details>
            : <span className="small muted">Coverage was broad on every measure we track.</span>}
        </div>
      </div>
      <dl className="vh-stats">
        <div><dt>papers judged</dt><dd className="num">{hiddenCount ? now.judged : res.coverage.papers_judged}{hiddenCount > 0 && <small>/{res.coverage.papers_judged}</small>}</dd></div>
        <div><dt>read in full</dt><dd className="num">{res.coverage.full_text_papers}</dd></div>
        <div><dt>quotes verified</dt><dd className="num">{res.coverage.quotes_verified}<small>/{res.coverage.quotes_total}</small></dd></div>
        <div><dt>sources answered</dt><dd className="num">{okSources}<small>/{Object.keys(res.source_status).length}</small></dd></div>
        {(res.coverage.papers_from_expansion ?? 0) > 0 && <div><dt>found via citations</dt><dd className="num">{res.coverage.papers_from_expansion}</dd></div>}
      </dl>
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
    <section aria-labelledby="who">
      <h2 id="who" className="sub">Who to cite</h2>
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

function PapersTab({ papers, claims, claim, onOpen, hidden, onToggle, onReset }: {
  papers: any[]; claims: any[]; claim: string; onOpen: (n: number) => void; hidden: Set<string>; onToggle: (k: string) => void; onReset: () => void
}) {
  const [q, setQ] = useState('')
  const [only, setOnly] = useState<'all' | 'anticipates' | 'partial' | 'related' | 'hidden'>('all')
  const [via, setVia] = useState(false), [full, setFull] = useState(false)
  const [sort, setSort] = useState<'evidence' | 'relevance' | 'year' | 'citations'>('evidence')
  const rows = useMemo(() => {
    const all = papers.map((p, i) => ({ p, n: i + 1, best: strongest(p, claim) }))
    const f = all.filter(({ p, best }) => (only === 'all' || (only === 'hidden' ? hidden.has(p.key) : best === only)) && (!via || p.via_citations) && (!full || p.has_full_text)
      && (!q || `${p.title} ${p.authors.join(' ')} ${p.year}`.toLowerCase().includes(q.toLowerCase())))
    const by: Record<string, (a: any, b: any) => number> = {
      evidence: (a, b) => RANK[b.best] - RANK[a.best] || a.n - b.n, relevance: (a, b) => b.p.relevance - a.p.relevance,
      year: (a, b) => (b.p.year || 0) - (a.p.year || 0), citations: (a, b) => (b.p.citations || 0) - (a.p.citations || 0) }
    return f.sort(by[sort])
  }, [papers, claim, q, only, via, full, sort, hidden])
  const counts = useMemo(() => {
    const c: Record<string, number> = { all: papers.length, anticipates: 0, partial: 0, related: 0, hidden: hidden.size }
    papers.forEach((p) => { const b = strongest(p, claim); if (b in c) c[b]++ })
    return c
  }, [papers, claim, hidden])
  const filters = ['all', 'anticipates', 'partial', 'related', ...(hidden.size ? ['hidden'] : [])] as const
  return (
    <div>
      <div className="toolbar" role="search">
        <label htmlFor="pq" className="sr">Search papers</label>
        <input id="pq" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search titles, authors, years" />
        <div className="segmented" role="group" aria-label="Show papers by strongest label">
          {filters.map((l) => (
            <button key={l} aria-pressed={only === l} onClick={() => setOnly(l as any)}>
              {l !== 'all' && l !== 'hidden' && <Glyph label={l} />}{l === 'all' ? 'All' : l === 'hidden' ? 'Hidden' : LABEL_TEXT[l]}<span className="count">{counts[l]}</span></button>))}
        </div>
        <label className="inline"><input type="checkbox" checked={via} onChange={(e) => setVia(e.target.checked)} /> Found via citations</label>
        <label className="inline"><input type="checkbox" checked={full} onChange={(e) => setFull(e.target.checked)} /> Full text read</label>
        <label className="inline">Sort
          <select value={sort} onChange={(e) => setSort(e.target.value as any)} style={{ width: 'auto' }}>
            <option value="evidence">Strongest evidence</option><option value="relevance">Relevance</option>
            <option value="year">Newest</option><option value="citations">Most cited</option></select></label>
      </div>
      <p className="small muted listnote" aria-live="polite">{rows.length} of {papers.length} papers{claim ? `, labels for ${claim}` : ''}.
        {' '}Use <span className="inline-eye"><b>Hide</b></span> on a paper to see how much overlap remains without it.
        {hidden.size > 0 && <> <button type="button" className="linkbtn" onClick={onReset}>Count all {hidden.size} hidden again</button></>}</p>
      <ul className="prow-list">
        {rows.map(({ p, n, best }) => {
          const off = hidden.has(p.key)
          return (
            <li key={p.key} className={`prow l-${off ? 'off' : best}${off ? ' is-hidden' : ''}`}>
              <button className="prow-main" onClick={() => onOpen(n)} aria-label={`Open evidence for P${n}: ${p.title}`}>
                <span className="prow-n mono">P{n}</span>
                <span className="prow-t"><span className="t">{p.title}</span>
                  <span className="m">{p.authors.slice(0, 2).join(', ')}{p.authors.length > 2 ? ' et al.' : ''} · {p.year || 'n.d.'}{p.citations != null ? ` · ${p.citations} cites` : ''}{p.via_citations ? ' · via citations' : ''}{off ? ' · hidden from the score' : ''}</span></span>
                <span className="prow-strip" aria-hidden="true">{claims.map((c) => {
                  const l = p.judgements.find((j: any) => j.claim_id === c.id)?.label || 'unrelated'
                  return <span key={c.id} className={claim && claim !== c.id ? 'faint' : ''} title={`${c.id}: ${LABEL_TEXT[l]}`}><Glyph label={l} /></span>
                })}</span>
                <span className="prow-best">{LABEL_TEXT[best]}</span>
              </button>
              <HideButton p={p} hidden={off} onToggle={onToggle} compact />
            </li>)
        })}
      </ul>
      {rows.length === 0 && <p className="empty">No paper matches these filters.</p>}
    </div>
  )
}

export default function ReportPage({ pid }: { pid: string }) {
  const { rid = '' } = useParams()
  const nav = useNavigate()
  const loc = useLocation()
  const { data: rep, error, reload } = useLoad(() => get(`/api/projects/${pid}/reports/${rid}`), [pid, rid])
  const [claim, setClaim] = useState('')
  const [sel, setSel] = useState(1)
  const [log, setLog] = useState<any[] | null>(null)
  const [confirm, setConfirm] = useState(false)
  const tab: Tab = (TABS.find((t) => `#${t.id}` === loc.hash)?.id) || 'overview'
  const setTab = (t: Tab) => nav({ hash: t === 'overview' ? '' : t }, { replace: true })
  const a = useAction()
  const active = rep && (rep.status === 'queued' || rep.status === 'running')
  usePoll(reload, 1500, !!active)
  const proj = useProject()
  useTitle(rep && (rep.idea ? `Report on ${rep.idea.title}` : `Report ${rid}`), proj.name)
  const res = rep?.result || {}
  const papers: any[] = res.papers || []
  const claims: any[] = res.claims || []
  const { hidden, toggle, clear } = useHidden(`${pid}-${rid}`)
  const baseScore = useMemo(() => score(papers, claims, new Set()), [papers, claims])
  const now = useMemo(() => score(papers, claims, hidden), [papers, claims, hidden])
  const hiddenCount = papers.filter((p) => hidden.has(p.key)).length
  useEffect(() => { if (sel > papers.length && papers.length) setSel(1) }, [papers.length, sel])
  useEffect(() => { if (tab === 'search' && !log && rep?.status === 'done') get(`/api/projects/${pid}/reports/${rid}/searches`).then(setLog) }, [tab, log, rep?.status, pid, rid])
  if (error) return <Err msg={error} />
  if (!rep) return <Loading what="Loading report" />
  const base = `/api/projects/${pid}/reports/${rid}`
  const open = (n: number) => { setSel(n); setTab('overview'); setTimeout(() => document.getElementById('evidence-pane')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }), 30) }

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
            <ExportMenu label="More" items={[{ label: 'Shareable web page (.html)', href: `${base}/export?format=html` }, { label: 'References as RIS', href: `${base}/export?format=ris` }, { label: 'References as CSL-JSON', href: `${base}/export?format=csl` }, { label: 'Plain reference list', href: `${base}/export?format=text` }]} />
          </div>
        )}
      </div>

      {active && (
        <div className="card running" aria-live="polite">
          <Pipeline progress={rep.progress} status={rep.status} />
          <LiveBar progress={rep.progress} active={!!active} />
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
          <Hero res={res} now={now} hiddenCount={hiddenCount} onReset={clear} />

          <div className={`rgrid${claims.length ? '' : ' solo'}`}>
          {claims.length > 0 && <aside className="rside"><ClaimNav claims={claims} claim={claim} setClaim={setClaim} per={now.perClaim} base={baseScore.perClaim} /></aside>}
          <div className="rmain">
          <div className="rtabs" role="tablist" aria-label="Report sections">
            {TABS.map((t) => (
              <button key={t.id} role="tab" id={`tab-${t.id}`} aria-selected={tab === t.id} aria-controls={`panel-${t.id}`} tabIndex={tab === t.id ? 0 : -1}
                onClick={() => setTab(t.id)}
                onKeyDown={(e) => {
                  const i = TABS.findIndex((x) => x.id === tab)
                  const n = e.key === 'ArrowRight' ? (i + 1) % TABS.length : e.key === 'ArrowLeft' ? (i - 1 + TABS.length) % TABS.length : -1
                  if (n >= 0) { e.preventDefault(); setTab(TABS[n].id); setTimeout(() => document.getElementById(`tab-${TABS[n].id}`)?.focus(), 0) }
                }}>
                {t.label}{t.id === 'papers' && <span className="count">{papers.length}</span>}
              </button>))}
          </div>

          <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="rpanel">
            {tab === 'overview' && (papers.length === 0 ? <p className="empty">No paper could be judged, so there is no evidence to map.</p> : (
              <div className="evgrid">
                <Orbit papers={papers} claim={claim} selected={sel} onSelect={setSel} hidden={hidden} />
                <div id="evidence-pane">{papers[sel - 1] && <PaperEvidence p={papers[sel - 1]} n={sel} claims={claims} claim={claim} total={papers.length} onStep={setSel}
                  hidden={hidden.has(papers[sel - 1].key)} onToggle={toggle} />}</div>
              </div>))}
            {tab === 'papers' && <PapersTab papers={papers} claims={claims} claim={claim} onOpen={open} hidden={hidden} onToggle={toggle} onReset={clear} />}
            {tab === 'matrix' && (
              <>
                <p className="hint">Point at a cell to follow its row and column; select it to read the evidence. Select a claim to focus the whole report on it.</p>
                <Heatmap claims={claims} papers={papers} onPick={open} claim={claim} setClaim={setClaim} hidden={hidden} />
                <Legend />
              </>)}
            {tab === 'cite' && <CitePanel base={base} title={rep.idea?.title || ''} />}
            {tab === 'help' && (
              <>
                <Alternatives pid={pid} rid={rid} res={res} reload={reload} />
                <Benchmarks pid={pid} rid={rid} res={res} reload={reload} />
                <RelatedWork pid={pid} rid={rid} res={res} reload={reload} />
                {rep.idea && <p className="hint">Have results from your own experiments? Add them, or upload a sheet or notebook, under <Link to={`/p/${pid}/idea/${rep.idea.id}#res-h`}>Your results</Link> for a review against these papers.</p>}
              </>)}
            {tab === 'search' && (
              <section aria-labelledby="srch">
                <h2 id="srch" className="sub">What was searched</h2>
                <p>{res.coverage.queries_run} queries across {Object.keys(res.source_status).length} sources, {fmtDate(rep.repro?.run_at)}. Found {res.coverage.papers_found} papers; judged {res.coverage.papers_judged}; {res.coverage.full_text_papers} with full text.</p>
                {res.expansion && <p>{expansionText(res.expansion)}</p>}
                <div className="chips" aria-label="Sources">{Object.entries(res.source_status).map(([n, st]) => <span key={n} className={`chip src ${st === 'ok' ? 'ok' : 'bad'}`}><b>{n}</b> {st === 'ok' ? 'answered' : String(st)}</span>)}</div>
                <h3 className="sub" style={{ marginTop: '1rem' }}>Queries</h3>
                <div className="chips">{res.queries.map((q: string) => <span key={q} className="chip">{q}</span>)}</div>
                {res.dropped_quotes > 0 && <Note kind="warn" title="Quotes dropped.">{res.dropped_quotes} quote{res.dropped_quotes === 1 ? '' : 's'} written by the model could not be found in the paper text and {res.dropped_quotes === 1 ? 'was' : 'were'} discarded.</Note>}
                {res.coverage?.judgements_reused > 0 && <Note kind="info" title="Reused judgements.">{res.coverage.judgements_reused} paper(s) were not sent to the model again; their earlier judgements were reused (same model, prompts and claims) and every quote was verified again against the stored text.</Note>}
                <details className="card flat"><summary>Full search log</summary>
                  {!log ? <Loading /> : <div className="tablewrap"><table><thead><tr><th>Source</th><th>Query</th><th>Results</th><th>Note</th></tr></thead><tbody>
                    {log.map((l, i) => <tr key={i}><td>{l.source}</td><td>{l.query}</td><td>{l.n_results}</td><td>{l.error || (l.cached ? 'from cache' : '')}</td></tr>)}</tbody></table></div>}
                </details>
                <details className="card flat"><summary>How this was produced (reproducibility record)</summary>
                  <pre>{JSON.stringify(rep.repro, null, 2)}</pre>
                  <p className="hint">Overlap = mean over claims of the strongest verified label (anticipates 1.0, partial 0.5, related 0.15). Only labels backed by a verified quote count. Result overlap: {res.overlap}.</p>
                </details>
              </section>)}
          </div>
          </div>
          </div>

          <div className="row actionsbar">
            <button onClick={() => a.run(async () => { const r = await post(`${base}/retry`); nav(`/p/${pid}/report/${r.id}`) })}>Re-check, reusing earlier judgements</button>
            <button onClick={() => a.run(async () => { const idea = rep.idea; const cfg = rep.repro?.config || {}
              const r = await post(`/api/projects/${pid}/ideas/${idea.id}/versions/${idea.version}/check`, { top_k: cfg.top_k || 20, fulltext_top: cfg.fulltext_top ?? 5, expand_seeds: cfg.expand_seeds ?? 3, expand_per_seed: cfg.expand_per_seed ?? 20 })
              nav(`/p/${pid}/report/${r.id}`) })}>Re-check from scratch</button>
            <button className="danger quiet" onClick={() => setConfirm(true)}>Delete report</button>
          </div>
          <Confirm open={confirm} title="Delete this report?" danger confirmLabel="Delete" onCancel={() => setConfirm(false)}
            onConfirm={() => a.run(async () => { await del(base); nav(`/p/${pid}/history`) })}><p>The search log and judgements for this report are removed.</p></Confirm>
        </>
      )}
    </>
  )
}
