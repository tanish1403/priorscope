import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { del, get, post, useLoad, usePoll } from '../api'
import { ExportMenu } from '../extras'
import { Badge, Err, Loading, Meter, Note, ProjectCrumbs, useAction, useProject, useTitle } from '../ui'

const KIND_NAME: Record<string, string> = { solver: 'Solver', researcher: 'Researcher', pipeline: 'Pipeline' }

const WHAT_NEXT: Record<string, string> = {
  decompose: 'The model restates your problem, splits it into sub-tasks and writes search queries. Nothing is searched yet.',
  search: 'Sends the queries below to the paper sources you enabled (rate limited, cached). Edit the queries first if you like.',
  approaches: 'The model groups the retrieved papers into approaches. Code then ranks them and checks every quote against the paper text.',
  baseline: 'The model writes a small baseline notebook for the approach you choose. It is not run yet; you will read the code first.',
  map_field: 'The model summarises themes and open problems from the retrieved papers.',
  directions: 'The model proposes candidate research directions. None has been checked for novelty yet.',
  novelty: 'Runs a real novelty check (search, judge, verify) on each direction you select. Pick up to three.',
  design: 'The model designs the smallest experiment for the direction you choose, as a notebook. It is not run yet.',
  run: 'Runs the notebook below in the sandbox: no network, time and memory limits, read-only data. Read the code before approving.',
  review: 'The model describes the real outputs. Code then flags any number it wrote that is not in the output.',
}

function Papers({ rows }: { rows: any[] }) {
  return (
    <table><thead><tr><th>Paper</th><th>Year</th><th>Cited</th><th>Venue</th><th>Relevance</th></tr></thead><tbody>
      {rows.slice(0, 40).map((p) => <tr key={p.key}><td>{p.url ? <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a> : p.title}</td><td>{p.year}</td><td>{p.citations ?? ''}</td><td>{p.top_venue ? <Badge kind="ok">★ {p.venue.length > 34 ? p.venue.slice(0, 33) + '…' : p.venue}</Badge> : (p.venue || p.source)}</td><td style={{ minWidth: '6rem' }}><Meter value={p.relevance} label="Relevance" /></td></tr>)}
    </tbody></table>
  )
}

function Artifact({ name, v, pid }: { name: string; v: any; pid: string }) {
  if (name === 'decompose') return (<><p>{v.restated}</p><strong>Sub-tasks</strong><ul>{v.subtasks.map((s: string) => <li key={s}>{s}</li>)}</ul><strong>Queries</strong><ul>{v.queries.map((s: string) => <li key={s}>{s}</li>)}</ul></>)
  if (name === 'search') return (<><p className="small">Found {v.found} papers; showing the {Math.min(40, v.papers.length)} closest that have abstracts.</p>
    {Object.entries(v.source_errors || {}).map(([k, e]) => <Note key={k} kind="warn" title={`${k} failed:`}>{String(e)}</Note>)}<Papers rows={v.papers} />
    <details><summary>Search log ({v.log.length})</summary><ul>{v.log.map((l: any, i: number) => <li key={i}>{l.source}: “{l.query}” → {l.n}{l.error ? ` (${l.error})` : ''}{l.cached ? ' (cache)' : ''}</li>)}</ul></details></>)
  if (name === 'approaches') return (<>
    <p className="hint">Ranked by: {v.score_formula}. Support = papers/5, recency from publication years, citations on a log scale. This is evidence strength, not quality.</p>
    {v.approaches.map((a: any, i: number) => (
      <article key={a.name} className="card flat">
        <h3 style={{ margin: 0 }}>{i + 1}. {a.name} <Badge kind="info">score {a.score}</Badge></h3>
        <p style={{ margin: '.2rem 0' }}>{a.description}</p>
        <p className="small muted" style={{ margin: 0 }}>support {a.parts.support} · recency {a.parts.recency} · citations {a.parts.citations} · verified result {a.parts.verified_results ? 'yes' : 'no'}</p>
        <details><summary>{a.papers.length} papers</summary><ul>{a.papers.map((p: any) => <li key={p.key}>{p.url ? <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a> : p.title} ({p.year})</li>)}</ul></details>
        {a.results.map((r: any, j: number) => <blockquote key={j} className="quote">“{r.quote}”<span className="src">{r.text} · <Badge kind="ok">Verified in the abstract of</Badge> {r.paper_title}</span></blockquote>)}
        {a.results.length === 0 && <p className="small muted">No reported result could be verified for this approach.</p>}
      </article>))}
    {v.dropped_results > 0 && <Note kind="warn">{v.dropped_results} reported result{v.dropped_results === 1 ? '' : 's'} written by the model could not be found in the paper and {v.dropped_results === 1 ? 'was' : 'were'} discarded.</Note>}
    {v.tradeoffs.length > 0 && (<><h3>Trade-offs</h3><Note kind="warn">{v.tradeoffs_label}</Note>
      <table><thead><tr><th>Approach</th><th>Strengths</th><th>Weaknesses</th><th>Choose when</th></tr></thead><tbody>
        {v.tradeoffs.map((t: any) => <tr key={t.name}><td>{t.name}</td><td>{t.strengths}</td><td>{t.weaknesses}</td><td>{t.choose_when}</td></tr>)}</tbody></table></>)}</>)
  if (name === 'baseline' || name === 'design') return (<>
    <p><strong>{v.title}</strong> {v.executed ? <Badge kind="ok">run</Badge> : <Badge kind="warn">not run yet: no results</Badge>}</p>
    {v.warnings.map((w: string) => <Note key={w} kind="warn">{w}</Note>)}
    {v.cells.map((c: string, i: number) => <details key={i} open={i === 0}><summary>Cell {i + 1}</summary><pre>{c}</pre></details>)}
    <a className="btn" href={`/api/projects/${pid}/notebooks/${v.notebook_id}/ipynb`} download>Download .ipynb</a></>)
  if (name === 'map_field') return (<><Note kind="warn">{v.label}</Note>{v.themes.map((t: any) => <article key={t.name} className="card flat"><h3 style={{ margin: 0 }}>{t.name}</h3><p style={{ margin: '.2rem 0' }}>{t.summary}</p>
    <details><summary>{t.papers.length} papers</summary><ul>{t.papers.map((p: any) => <li key={p.key}>{p.title}</li>)}</ul></details></article>)}
    <strong>Open problems</strong><ul>{v.open_problems.map((o: string) => <li key={o}>{o}</li>)}</ul></>)
  if (name === 'directions') return (<><Note kind="warn">{v.label}</Note><ol>{v.directions.map((d: any) => <li key={d.title}><strong>{d.title}.</strong> {d.idea}</li>)}</ol></>)
  if (name === 'novelty') return (<ul>{v.items.map((it: any) => <li key={it.report_id}><strong>{it.title}</strong>: <Link to={`/p/${pid}/report/${it.report_id}`}>open its novelty report</Link></li>)}</ul>)
  if (name === 'run') {
    if (!v.ok) return <Note kind="bad" title="The run did not complete.">{v.error}</Note>
    return (<>
      <p className="small">Network blocked: <Badge kind={v.sandbox?.network_blocked ? 'ok' : 'warn'}>{v.sandbox?.network_blocked ? `yes (${v.sandbox.wrapper})` : 'NOT verified'}</Badge> · limit {v.sandbox?.timeout_s}s / {v.sandbox?.memory_mb} MB · took {v.seconds}s</p>
      {v.cells.map((c: any, i: number) => (<div key={i}><strong>Cell {i + 1} output</strong>{c.stdout && <pre>{c.stdout}</pre>}{c.result && <pre>{c.result}</pre>}{c.stderr && <pre>{c.stderr}</pre>}{c.error && <pre style={{ borderColor: 'var(--bad)' }}>{c.error}</pre>}{!c.stdout && !c.result && !c.error && <p className="small muted">No output.</p>}</div>))}
      {v.figures?.map((f: string, i: number) => <img key={i} className="fig" alt={`Figure ${i + 1} produced by the run`} src={`data:image/png;base64,${f}`} />)}</>)
  }
  if (name === 'review') return (<>{v.summary ? <p>{v.summary}</p> : null}<Note kind={v.unverified_numbers?.length ? 'bad' : 'ok'} title={v.unverified_numbers?.length ? 'Check these numbers.' : 'Numbers checked.'}>{v.note}</Note></>)
  return <pre>{JSON.stringify(v, null, 2)}</pre>
}

export default function RunPage({ pid }: { pid: string }) {
  const { rid = '' } = useParams()
  const { data: run, error, reload } = useLoad(() => get(`/api/projects/${pid}/runs/${rid}`), [pid, rid])
  const [queries, setQueries] = useState(''), [choice, setChoice] = useState(0), [selected, setSelected] = useState<number[]>([0]), [cells, setCells] = useState<string[]>([])
  const a = useAction(), u = useAction()
  const running = run?.status === 'running'
  usePoll(reload, 1500, !!running)
  const proj = useProject()
  useTitle(run && `${KIND_NAME[run.kind] || run.kind} run`, proj.name)
  const st = run?.state || {}
  const nbKey = st.baseline ? 'baseline' : 'design'
  useEffect(() => {
    if (!run) return
    if (run.step === 'search' && st.decompose) setQueries(st.decompose.queries.join('\n'))
    if (run.step === 'run' && st[nbKey]) setCells(st[nbKey].cells)
  }, [run?.step, run?.status])
  if (error) return <Err msg={error} />
  if (!run) return <Loading />
  const base = `/api/projects/${pid}/runs/${rid}`
  const doneSteps = run.steps.filter((s: any) => s.done)
  const canAct = run.status === 'awaiting_approval' || run.status === 'failed'

  function edits() {
    if (run.step === 'search') return { queries: queries.split('\n').map((q: string) => q.trim()).filter(Boolean) }
    if (run.step === 'baseline' || run.step === 'design') return { choice }
    if (run.step === 'novelty') return { selected }
    if (run.step === 'run') return { cells }
    return {}
  }
  const label = run.steps.find((s: any) => s.name === run.step)?.label

  return (
    <>
      <ProjectCrumbs tail={[{ to: `/p/${pid}/runs`, label: 'Runs' }, { label: `${KIND_NAME[run.kind] || run.kind} run` }]} />
      <h1 className="pagetitle">{KIND_NAME[run.kind] || run.kind}: {run.topic.slice(0, 90)}{run.topic.length > 90 ? '…' : ''}</h1>
      <ol className="steps" aria-label="Steps">
        {run.steps.map((s: any) => <li key={s.name} className={s.done ? 'done' : s.name === run.step && run.status !== 'done' ? 'cur' : ''} aria-current={s.name === run.step && run.status !== 'done' ? 'step' : undefined}>{s.label}{s.done ? ' ✓' : ''}</li>)}
      </ol>

      {run.status === 'done' && <Note kind="ok" title="All steps finished.">Everything above stays saved in this project.</Note>}
      {st.error && <Note kind="bad" title="That step failed.">{st.error} You can approve it again to retry.</Note>}

      {canAct && run.status !== 'done' && (
        <section className="card" aria-labelledby="gate" style={{ borderColor: 'var(--accent)', borderWidth: 2 }}>
          <h2 id="gate" className="sub">Next step: {label}</h2>
          <p>{WHAT_NEXT[run.step]}</p>
          {run.step === 'search' && (<><label htmlFor="q">Search queries (one per line)</label><textarea id="q" value={queries} onChange={(e) => setQueries(e.target.value)} /></>)}
          {run.step === 'baseline' && st.approaches && (<fieldset style={{ border: 0, padding: 0 }}><legend style={{ fontWeight: 600 }}>Which approach should the baseline implement?</legend>
            {st.approaches.approaches.map((x: any, i: number) => <div key={x.name}><label className="inline"><input type="radio" name="ch" checked={choice === i} onChange={() => setChoice(i)} /> {x.name} (score {x.score})</label></div>)}</fieldset>)}
          {run.step === 'novelty' && st.directions && (<fieldset style={{ border: 0, padding: 0 }}><legend style={{ fontWeight: 600 }}>Directions to novelty-check (1 to 3)</legend>
            {st.directions.directions.map((d: any, i: number) => <div key={d.title}><label className="inline"><input type="checkbox" checked={selected.includes(i)} onChange={(e) => setSelected(e.target.checked ? [...selected, i] : selected.filter((x) => x !== i))} /> {d.title}</label></div>)}</fieldset>)}
          {run.step === 'design' && st.novelty && (<fieldset style={{ border: 0, padding: 0 }}><legend style={{ fontWeight: 600 }}>Which direction should the experiment test? Read each novelty report first.</legend>
            {st.novelty.items.map((x: any, i: number) => <div key={x.report_id}><label className="inline"><input type="radio" name="dc" checked={choice === i} onChange={() => setChoice(i)} /> {x.title}</label> <Link to={`/p/${pid}/report/${x.report_id}`}>report</Link></div>)}</fieldset>)}
          {run.step === 'run' && st[nbKey] && (<>
            {st[nbKey].warnings.map((w: string) => <Note key={w} kind="warn">{w}</Note>)}
            <p className="hint">You can edit the code. It runs exactly as written below.</p>
            {cells.map((c, i) => <div key={i}><label htmlFor={`c${i}`}>Cell {i + 1}</label><textarea id={`c${i}`} className="code" value={c} onChange={(e) => setCells(cells.map((x, j) => j === i ? e.target.value : x))} spellCheck={false} /></div>)}</>)}
          <Err msg={a.error} advice={a.advice} />
          <div className="row" style={{ marginTop: '.7rem' }}>
            <button className="primary" disabled={a.busy} onClick={() => a.run(async () => { await post(`${base}/advance`, { edits: edits() }); reload() })}>{run.step === 'run' ? 'Approve and run in sandbox' : 'Approve and run this step'}</button>
            {run.can_go_back && <button disabled={u.busy} onClick={() => u.run(async () => { await post(`${base}/back`); reload() })}>Undo last step</button>}
          </div>
          <Err msg={u.error} />
        </section>
      )}
      {running && <div className="card" aria-live="polite"><Badge kind="info">Running</Badge> {label}… <span className="muted">This page updates by itself.</span></div>}

      <div className="topline" style={{ marginTop: '1.6rem' }}>
        <h2 style={{ margin: 0 }}>Results so far</h2>
        <div className="row">
          {doneSteps.length > 0 && <a className="btn" href={`${base}/export`} download>Export run as Markdown</a>}
          {run.state?.search && <ExportMenu label="Papers found" items={[{ label: 'BibTeX', href: `${base}/export?format=bibtex` }, { label: 'RIS', href: `${base}/export?format=ris` }, { label: 'CSL-JSON', href: `${base}/export?format=csl` }]} />}
        </div>
      </div>
      {doneSteps.length === 0 && <p className="muted">Nothing yet. Approve the first step above.</p>}
      {[...doneSteps].reverse().map((s: any, i: number) => (
        <details key={s.name} className="card" open={i === 0}><summary>{s.label}</summary><Artifact name={s.name} v={st[s.name]} pid={pid} /></details>
      ))}
      <div className="row" style={{ marginTop: '1rem' }}>
        <button className="small danger" disabled={running} onClick={() => del(base).then(() => window.history.back())}>Delete this run</button>
      </div>
    </>
  )
}
