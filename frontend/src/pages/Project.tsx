import { useState } from 'react'
import { Link, Route, Routes, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, del, fmtDate, get, patch, post, useLoad } from '../api'
import { Badge, Confirm, Crumbs, Err, Loading, Note, ProjectCtx, Tabs, CONF_KIND, VERDICT_KIND, useAction, useTitle } from '../ui'
import IdeaPage from './Idea'
import { Applied, Dropzone, Material, MaterialReview } from '../Material'
import ReportPage from './Report'
import RunPage from './Run'

const STATUS_KIND: Record<string, 'ok' | 'warn' | 'bad' | 'info'> = { done: 'ok', failed: 'bad', cancelled: 'warn', running: 'info', queued: 'info', awaiting_approval: 'warn' }

function Ideas({ pid }: { pid: string }) {
  const { data, error, loading, reload } = useLoad(() => get(`/api/projects/${pid}/ideas`), [pid])
  const [title, setTitle] = useState(''), [text, setText] = useState('')
  const [mat, setMat] = useState<Material | null>(null), [extra, setExtra] = useState<Applied | null>(null)
  const [pick, setPick] = useState<number[]>([]), [style, setStyle] = useState('join'), [merged, setMerged] = useState<any>(null)
  const a = useAction(), nav = useNavigate(), m = useAction()
  const flip = (id: number) => setPick((x) => (x.includes(id) ? x.filter((y) => y !== id) : x.length < 6 ? [...x, id] : x))
  return (
    <div className="two">
      <section className="card" aria-labelledby="ni">
        <h2 id="ni" style={{ marginTop: 0 }}>New idea</h2>
        <form onSubmit={(e) => { e.preventDefault(); a.run(async () => { const i = await post(`/api/projects/${pid}/ideas`, { title, text, claims: extra?.claims || [], results: extra?.results || '' }); nav(`/p/${pid}/idea/${i.id}`) }) }}>
          <label htmlFor="it">Short title</label>
          <input id="it" type="text" value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={300} />
          <label htmlFor="ix">Describe the idea</label>
          <textarea id="ix" value={text} onChange={(e) => setText(e.target.value)} required minLength={10} maxLength={20000} />
          <p className="hint">What problem, what method, in what setting, and what you think is new. A few sentences is enough.</p>
          {!mat && <Dropzone compact onRead={setMat} label="Fill this from files" />}
          {mat && <MaterialReview m={mat} applyLabel="Fill the form" onDiscard={() => setMat(null)}
            onApply={(x) => { if (x.text) setText(x.text); if (x.title && !title) setTitle(x.title); setExtra(x); setMat(null) }} />}
          {extra && (extra.claims.length > 0 || extra.results) && (
            <p className="attached small">{extra.claims.length > 0 && <span className="chip">{extra.claims.length} claims drafted</span>}
              {extra.results && <span className="chip">Results data attached</span>}
              <button type="button" className="small quiet" onClick={() => setExtra(null)}>Remove</button></p>)}
          <Err msg={a.error} />
          <div style={{ marginTop: '.6rem' }}><button className="primary" disabled={a.busy}>Save idea</button></div>
        </form>
      </section>
      <section aria-labelledby="yi">
        <h2 id="yi" style={{ marginTop: 0 }}>Ideas</h2>
        {loading && <Loading />}<Err msg={error} />
        {data?.length === 0 && <p className="muted">No ideas yet.</p>}
        {data && data.length >= 2 && <p className="hint">Tick two or more ideas to merge them into one.</p>}
        {pick.length >= 2 && (
          <div className="selbar" role="region" aria-label="Merge ideas">
            <span><strong>{pick.length}</strong> selected</span>
            <label className="inline"><input type="radio" name="ms" checked={style === 'join'} onChange={() => setStyle('join')} /> Join as written</label>
            <label className="inline"><input type="radio" name="ms" checked={style === 'model'} onChange={() => setStyle('model')} /> Let my model reword them</label>
            <span className="grow" />
            <button className="primary" disabled={m.busy} onClick={() => m.run(async () => { setMerged(await post(`/api/projects/${pid}/ideas/merge`, { idea_ids: pick, style })); setPick([]); reload() })}>Merge ideas</button>
          </div>
        )}
        <Err msg={m.error} />
        {merged && (
          <Note kind="ok" title={`Created “${merged.title}”.`}>
            {merged.note} {merged.claims_kept ? `${merged.claims_kept} claim${merged.claims_kept === 1 ? '' : 's'} carried over, duplicates removed.` : 'The ideas had no saved claims yet: extract them on the next page.'}{' '}
            {merged.overlaps.map((o: any) => `${o.a} and ${o.b} share ${Math.round(o.shared_terms * 100)}% of their wording.`).join(' ')}{' '}
            <Link to={`/p/${pid}/idea/${merged.id}`}>Open the merged idea</Link>
          </Note>
        )}
        {data?.map((i: any) => (
          <article key={i.id} className="card flat" style={{ display: 'flex', gap: '.7rem', alignItems: 'flex-start' }}>
            <label className="pick"><input type="checkbox" checked={pick.includes(i.id)} onChange={() => flip(i.id)} /><span className="sr">Select {i.title} for merging</span></label>
            <div>
            <h3 style={{ margin: 0 }}><Link to={`/p/${pid}/idea/${i.id}`}>{i.title}</Link></h3>
            <p className="small muted" style={{ margin: 0 }}>{i.latest_version} version{i.latest_version === 1 ? '' : 's'} · created {fmtDate(i.created_at)}</p>
            </div>
          </article>
        ))}
        {data && <button className="small" onClick={reload}>Refresh</button>}
      </section>
    </div>
  )
}

const SHORT: Record<string, string> = { decompose: 'Plan queries', search: 'Search papers', approaches: 'Rank known approaches', baseline: 'Baseline notebook',
  map_field: 'Map the field', directions: 'New directions', novelty: 'Novelty check', design: 'Design experiment', run: 'Run in sandbox', review: 'Interpret results' }
const PLANS: { id: string; title: string; text: string; kind: string; parts?: string[]; preset?: string }[] = [
  { id: 'solver', title: 'Solve a problem', text: 'Find the best known approaches, ranked, with baseline code.', kind: 'solver', parts: ['decompose', 'search', 'approaches', 'baseline', 'run', 'review'] },
  { id: 'researcher', title: 'Find something new', text: 'Map the field, propose directions, novelty-check them, design an experiment.', kind: 'researcher', parts: ['decompose', 'search', 'map_field', 'directions', 'novelty', 'design', 'run', 'review'] },
  { id: 'full', title: 'Full pipeline', text: 'Known approaches and new directions in one run, ending with one combined report.', kind: 'pipeline', preset: 'full', parts: ['decompose', 'search', 'approaches', 'map_field', 'directions', 'novelty', 'design', 'run', 'review'] },
  { id: 'custom', title: 'Build your own', text: 'Pick any stages. Priorscope adds what each one needs.', kind: 'pipeline', parts: ['decompose', 'search', 'approaches', 'map_field'] },
]

function planProblem(parts: string[], needs: Record<string, string[]>): string {
  const w = new Set(parts)
  if (w.size < 2) return 'Pick at least two stages.'
  if (w.has('baseline') && w.has('design')) return 'Pick one experiment source: a baseline of a known approach, or a design from a new direction.'
  if (w.has('run') && !w.has('baseline') && !w.has('design')) return 'Running code needs a notebook: add the baseline or the experiment design stage.'
  for (const x of parts) for (const n of needs[x] || []) if (!w.has(n)) return `“${SHORT[x]}” needs “${SHORT[n]}”.`
  return ''
}

function Runs({ pid }: { pid: string }) {
  const { data, error, loading } = useLoad(() => get(`/api/projects/${pid}/runs`), [pid])
  const { data: opts } = useLoad(() => get('/api/pipeline-options'), [])
  const [plan, setPlan] = useState('solver'), [topic, setTopic] = useState('')
  const [custom, setCustom] = useState<string[]>(PLANS[3].parts!)
  const a = useAction(), nav = useNavigate()
  const needs: Record<string, string[]> = Object.fromEntries((opts?.stages || []).map((x: any) => [x.name, x.needs]))
  const order: string[] = (opts?.stages || []).map((x: any) => x.name)
  const cur = PLANS.find((x) => x.id === plan)!
  const parts = plan === 'custom' ? order.filter((x) => custom.includes(x)) : cur.parts!
  const problem = plan === 'custom' && opts ? planProblem(parts, needs) : ''
  function toggle(name: string) {
    setCustom((c) => {
      const on = c.includes(name)
      let n = on ? c.filter((x) => x !== name) : [...c, name]
      if (!on) {                                   // adding a stage also adds what it needs, one level at a time
        const add = (x: string) => (needs[x] || []).forEach((d) => { if (!n.includes(d)) { n = [...n, d]; add(d) } })
        add(name)
        if (name === 'baseline') n = n.filter((x) => x !== 'design')
        if (name === 'design') n = n.filter((x) => x !== 'baseline')
        if (name === 'run' && !n.includes('baseline') && !n.includes('design')) { n = [...n, 'approaches', 'baseline']; add('approaches') }
      } else {                                     // removing a stage removes whatever depended on it
        const drop = (x: string) => order.forEach((y) => { if (n.includes(y) && (needs[y] || []).includes(x)) { n = n.filter((z) => z !== y); drop(y) } })
        drop(name)
      }
      n = [...new Set(n)]
      if (!n.includes('baseline') && !n.includes('design')) n = n.filter((z) => z !== 'run')   // nothing left to run
      if (!n.includes('run')) n = n.filter((z) => z !== 'review')
      return n
    })
  }
  return (
    <div className="two">
      <section className="card" aria-labelledby="nr">
        <h2 id="nr" style={{ marginTop: 0 }}>Start a guided run</h2>
        <form onSubmit={(e) => { e.preventDefault(); a.run(async () => {
          const body: any = cur.kind === 'pipeline' ? { kind: 'pipeline', topic, ...(cur.preset ? { preset: cur.preset } : { parts }) } : { kind: cur.kind, topic }
          const r = await post(`/api/projects/${pid}/runs`, body); nav(`/p/${pid}/run/${r.id}`) }) }}>
          <fieldset className="plans">
            <legend>What do you want to do?</legend>
            {PLANS.map((x) => (
              <label key={x.id} className={`plan${plan === x.id ? ' on' : ''}`}>
                <input type="radio" name="plan" checked={plan === x.id} onChange={() => setPlan(x.id)} />
                <span><strong>{x.title}</strong><span className="small muted">{x.text}</span></span>
              </label>
            ))}
          </fieldset>
          <p className="small" style={{ margin: '.8rem 0 .3rem' }}><strong>Stages, in order:</strong></p>
          <ol className="flow" aria-label="Stages in this run">
            {parts.map((x) => <li key={x}>{SHORT[x]}</li>)}
          </ol>
          {plan === 'custom' && (
            <div className="chips" role="group" aria-label="Choose stages">
              {order.map((x) => <button type="button" key={x} className="chip" aria-pressed={custom.includes(x)} onClick={() => toggle(x)}>{SHORT[x]}</button>)}
            </div>
          )}
          {problem && <Note kind="warn">{problem}</Note>}
          <label htmlFor="rt">{plan === 'solver' ? 'Describe the problem' : 'Describe the problem, field or goal'}</label>
          <textarea id="rt" value={topic} onChange={(e) => setTopic(e.target.value)} required minLength={10} maxLength={6000} />
          <p className="hint">Every stage waits for your approval before it runs. You can edit what it found and go back one stage at any time.</p>
          <Err msg={a.error} />
          <button className="primary" disabled={a.busy || !!problem}>Start</button>
        </form>
      </section>
      <section aria-labelledby="yr">
        <h2 id="yr" style={{ marginTop: 0 }}>Runs</h2>
        {loading && <Loading />}<Err msg={error} />
        {data?.length === 0 && <p className="muted">No runs yet.</p>}
        {data?.map((r: any) => (
          <article key={r.id} className="card flat">
            <h3 style={{ margin: 0 }}><Link to={`/p/${pid}/run/${r.id}`}>{r.topic}</Link></h3>
            <p className="small muted" style={{ margin: 0 }}><Badge kind="">{r.kind}</Badge> <Badge kind={STATUS_KIND[r.status] || ''}>{r.status.replace('_', ' ')}</Badge> · {fmtDate(r.updated_at)}</p>
          </article>
        ))}
      </section>
    </div>
  )
}

function Experiments({ pid }: { pid: string }) {
  const { data, error, loading } = useLoad(() => get(`/api/projects/${pid}/notebooks`), [pid])
  return (
    <>
      <h2 style={{ marginTop: 0 }}>Notebooks</h2>
      <p className="muted">Code is written by the model. A notebook only contains results if it was run in the sandbox, and then they are the real outputs of that run.</p>
      {loading && <Loading />}<Err msg={error} />
      {data?.length === 0 && <p className="muted">No notebooks yet. They appear when a guided run reaches the baseline or design step.</p>}
      <table><thead><tr><th>Title</th><th>Status</th><th>Created</th><th>File</th></tr></thead><tbody>
        {data?.map((n: any) => (
          <tr key={n.id}><td>{n.title}</td>
            <td>{n.executed ? <Badge kind="ok">Run in sandbox</Badge> : <Badge kind="warn">Not run: no results</Badge>}</td>
            <td>{fmtDate(n.created_at)}</td>
            <td><a href={`/api/projects/${pid}/notebooks/${n.id}/ipynb`} download>Download .ipynb</a></td></tr>
        ))}
      </tbody></table>
    </>
  )
}

function Notes({ pid }: { pid: string }) {
  const { data, error, reload } = useLoad(() => get(`/api/projects/${pid}/notes`), [pid])
  const [body, setBody] = useState(''), [doomed, setDoomed] = useState<any>(null)
  const a = useAction(), d = useAction()
  return (
    <>
      <h2 style={{ marginTop: 0 }}>Notes</h2>
      <form onSubmit={(e) => { e.preventDefault(); a.run(async () => { await post(`/api/projects/${pid}/notes`, { body }); setBody(''); reload() }) }}>
        <label htmlFor="nb">Add a note</label>
        <textarea id="nb" value={body} onChange={(e) => setBody(e.target.value)} required />
        <Err msg={a.error} /><button className="primary" disabled={a.busy || !body.trim()} style={{ marginTop: '.5rem' }}>Add note</button>
      </form>
      <Err msg={error} /><Err msg={d.error} />
      {data?.length === 0 && <p className="muted">No notes yet. Notes are private to this project, for anything you want to remember.</p>}
      {data?.map((n: any) => (
        <article key={n.id} className="card flat"><p style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{n.body}</p>
          <div className="row" style={{ justifyContent: 'space-between', marginTop: '.4rem' }}><span className="small muted">{fmtDate(n.created_at)}</span>
            <button className="small danger quiet" onClick={() => setDoomed(n)}>Delete</button></div></article>
      ))}
      <Confirm open={!!doomed} title="Delete this note?" danger confirmLabel="Delete note" disabled={d.busy} onCancel={() => setDoomed(null)}
        onConfirm={() => d.run(async () => { await del(`/api/projects/${pid}/notes/${doomed.id}`); setDoomed(null); reload() })}>
        <p>The note is removed for good.</p>
      </Confirm>
    </>
  )
}

function History({ pid }: { pid: string }) {
  const { data, error, loading } = useLoad(() => get(`/api/projects/${pid}/reports`), [pid])
  return (
    <>
      <h2 style={{ marginTop: 0 }}>Report history</h2>
      {loading && <Loading />}<Err msg={error} />
      {data?.length === 0 && <p className="muted">No novelty checks yet.</p>}
      <table><thead><tr><th>Report</th><th>Status</th><th>Result</th><th>Confidence</th><th>Started</th></tr></thead><tbody>
        {data?.map((r: any) => (
          <tr key={r.id}><td><Link to={`/p/${pid}/report/${r.id}`}>Report {r.id}</Link></td>
            <td><Badge kind={STATUS_KIND[r.status] || ''}>{r.status}</Badge></td>
            <td>{r.verdict ? <Badge kind={VERDICT_KIND[r.verdict]}>{r.verdict.replace(/_/g, ' ')}</Badge> : ''}</td>
            <td>{r.confidence ? <Badge kind={CONF_KIND[r.confidence]}>{r.confidence}</Badge> : ''}</td>
            <td>{fmtDate(r.created_at)}</td></tr>
        ))}
      </tbody></table>
    </>
  )
}

export default function Project() {
  const { pid = '' } = useParams()
  const loc = useLocation()
  const { data: p, error, reload } = useLoad(() => get(`/api/projects/${pid}`), [pid])
  const [confirm, setConfirm] = useState(false), [renaming, setRenaming] = useState(false), [name, setName] = useState('')
  const a = useAction(), nav = useNavigate()
  // Idea, report and run pages are one level deeper: they show their own heading and breadcrumb instead of the project header.
  const nested = /^\/p\/[^/]+\/(idea|report|run)\//.test(loc.pathname)
  useTitle(!nested && p?.name)
  if (error) return <><Err msg={error} /><p><Link to="/projects">Back to projects</Link></p></>
  if (!p) return <Loading what="Loading project" />
  return (
    <ProjectCtx.Provider value={{ pid, name: p.name }}>
      {!nested && (<>
        <Crumbs items={[{ to: '/projects', label: 'Projects' }, { label: p.name }]} />
        <div className="topline">
          {renaming ? (
            <form className="row" onSubmit={(e) => { e.preventDefault(); a.run(async () => { await patch(`/api/projects/${pid}`, { name, mode: p.mode }); setRenaming(false); reload() }) }}>
              <label htmlFor="rn" className="sr">Project name</label><input id="rn" type="text" value={name} onChange={(e) => setName(e.target.value)} required autoFocus />
              <button className="primary">Save</button><button type="button" onClick={() => setRenaming(false)}>Cancel</button>
            </form>
          ) : <h1 style={{ margin: 0 }}>{p.name}</h1>}
          <div className="row">
            <button onClick={() => { setName(p.name); setRenaming(true) }}>Rename</button>
            <a className="btn" href={`/api/projects/${pid}/export`} download>Export (.zip)</a>
            <button className="danger quiet" onClick={() => setConfirm(true)}>Delete</button>
          </div>
        </div>
        <Err msg={a.error} />
        <Tabs items={[{ to: `/p/${pid}`, label: 'Ideas', end: true }, { to: `/p/${pid}/runs`, label: 'Runs' }, { to: `/p/${pid}/experiments`, label: 'Experiments' }, { to: `/p/${pid}/notes`, label: 'Notes' }, { to: `/p/${pid}/history`, label: 'History' }]} />
      </>)}
      <Routes>
        <Route index element={<Ideas pid={pid} />} />
        <Route path="runs" element={<Runs pid={pid} />} />
        <Route path="experiments" element={<Experiments pid={pid} />} />
        <Route path="notes" element={<Notes pid={pid} />} />
        <Route path="history" element={<History pid={pid} />} />
        <Route path="idea/:iid" element={<IdeaPage pid={pid} />} />
        <Route path="report/:rid" element={<ReportPage pid={pid} />} />
        <Route path="run/:rid" element={<RunPage pid={pid} />} />
      </Routes>
      <Confirm open={confirm} title="Delete this project?" danger confirmLabel="Delete project" onCancel={() => setConfirm(false)}
        onConfirm={() => a.run(async () => { await del(`/api/projects/${pid}`); nav('/projects') })}>
        <p>This permanently deletes “{p.name}”, with its ideas, reports, runs, notebooks and notes. Export it first if you may want it back.</p>
      </Confirm>
    </ProjectCtx.Provider>
  )
}
