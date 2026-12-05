import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, fmtDate, get, post, useLoad } from '../api'
import { Badge, Err, Loading, useAction, useTitle } from '../ui'

const MODE: Record<string, string> = { novelty: 'Novelty check', solver: 'Solver', researcher: 'Researcher' }

export default function Projects() {
  useTitle('Projects')
  const { data, error, loading, reload } = useLoad(() => get('/api/projects'), [])
  const [name, setName] = useState(''), [mode, setMode] = useState('novelty')
  const a = useAction(), imp = useAction(), nav = useNavigate()
  return (
    <>
      <header className="pagehead"><h1>Projects</h1>
        <p>Each project keeps its own ideas, runs, results, notes and history. Nobody else can see yours.</p></header>
      <div className="two">
        <section className="card" aria-labelledby="new-h">
          <h2 id="new-h" style={{ marginTop: 0 }}>New project</h2>
          <form onSubmit={(e) => { e.preventDefault(); a.run(async () => { const p = await post('/api/projects', { name, mode }); nav(`/p/${p.id}`) }) }}>
            <label htmlFor="pn">Name</label>
            <input id="pn" type="text" value={name} onChange={(e) => setName(e.target.value)} required maxLength={200} />
            <label htmlFor="pm">What do you want to do?</label>
            <select id="pm" value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value="novelty">Check whether an idea is novel</option>
              <option value="solver">Solve a problem: best known approaches</option>
              <option value="researcher">Find something new (guided, step by step)</option>
            </select>
            <p className="hint">You can use every feature in any project; this only sets the starting point.</p>
            <Err msg={a.error} />
            <button className="primary" disabled={a.busy || !name.trim()}>Create project</button>
          </form>
          <h3 style={{ marginTop: '1.2rem' }}>Import a project</h3>
          <label htmlFor="imp" className="hint" style={{ fontWeight: 400 }}>A .zip exported from Priorscope on another machine. It becomes your own copy.</label>
          <input id="imp" type="file" accept=".zip" onChange={(e) => {
            const f = e.target.files?.[0]; if (!f) return
            const fd = new FormData(); fd.append('file', f)
            imp.run(async () => { const p = await api('POST', '/api/projects/import', fd); nav(`/p/${p.id}`) }); e.target.value = ''
          }} />
          <Err msg={imp.error} />
        </section>
        <section aria-labelledby="your-h">
          <h2 id="your-h" style={{ marginTop: 0 }}>Your projects</h2>
          {loading && <Loading />}<Err msg={error} />
          {data && data.length === 0 && <div className="card empty"><p style={{ margin: 0 }}>No projects yet. Create one on the left, or paste an idea on the Desk.</p></div>}
          <div className="card" style={{ padding: '.2rem 1.1rem' }} hidden={!data || data.length === 0}>
            {data?.map((p: any) => (
              <div key={p.id} className="projrow">
                <Link to={`/p/${p.id}`}>{p.name}</Link>
                <span className="small muted"><Badge kind="">{MODE[p.mode]}</Badge> Updated {fmtDate(p.updated_at)}</span>
              </div>
            ))}
          </div>
          {data && data.length > 0 && <button onClick={reload} className="small">Refresh</button>}
        </section>
      </div>
    </>
  )
}
