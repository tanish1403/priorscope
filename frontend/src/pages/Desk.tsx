import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { fmtDate, get, post, useLoad } from '../api'
import { useApp } from '../App'
import { Applied, Dropzone, Material, MaterialReview } from '../Material'
import { Badge, Err, Gauge, Loading, ReticleBg, VERDICT_COLOR, VERDICT_TITLE, useAction, useTitle } from '../ui'

export default function Desk() {
  useTitle('Desk')
  const nav = useNavigate()
  const { me, settings } = useApp()
  const { data: ov, loading } = useLoad(() => get('/api/projects/overview'), [])
  const { data: profiles } = useLoad(() => get('/api/providers'), [])
  const [text, setText] = useState('')
  const [mat, setMat] = useState<Material | null>(null)
  const [extra, setExtra] = useState<Applied | null>(null)
  const a = useAction()
  const hasModel = !!profiles?.some((p: any) => p.model)
  const todo = [
    { done: hasModel, label: 'Add a model that will read papers for you', to: '/models', cta: 'Open Models' },
    { done: !!ov && ov.checks > 0, label: 'Run your first check', to: undefined, cta: '' },
    { done: !!settings?.onboarded, label: 'Take the 5-minute setup', to: '/welcome', cta: 'Take the 5-minute setup' },
  ]
  const loaded = !!(ov && settings && profiles)
  const ready = loaded && todo.every((t) => t.done)
  return (
    <>
      <section className="hero" aria-labelledby="hh">
        <h1 id="hh">Is your idea already out there, {me.username}?</h1>
        <p className="muted">Describe it in a few sentences. Priorscope finds the closest published work and shows the exact lines that overlap.</p>
        <form className="composer" onSubmit={(e) => { e.preventDefault(); a.run(async () => { const r = await post('/api/projects/quick', { text, title: extra?.title || '', claims: extra?.claims || [], results: extra?.results || '' }); nav(`/p/${r.project_id}/idea/${r.idea_id}`) }) }}>
          <ReticleBg />
          <label htmlFor="q" className="sr">Describe your research idea</label>
          <textarea id="q" value={text} onChange={(e) => setText(e.target.value)} minLength={10} maxLength={20000} required aria-describedby="q-hint"
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); e.currentTarget.form?.requestSubmit() } }}
            placeholder="For example: detect hairline cracks in concrete bridge decks by fusing dawn thermal images with RGB images, using a small vision transformer." />
          <div className="bar">
            <span className="hint" id="q-hint">You review the claims before anything is searched, or <Link to="/finder">find papers on a topic</Link>. <span className="kbdhint">Press <kbd>Ctrl</kbd> + <kbd>Enter</kbd> to start.</span></span>
            <button className="primary" disabled={a.busy || text.trim().length < 10}>{a.busy ? 'Saving…' : 'Start a check'}</button>
          </div>
          {extra && (extra.claims.length > 0 || extra.results) && (
            <p className="attached small" aria-live="polite">
              {extra.title && <span className="chip">Title: {extra.title}</span>}
              {extra.claims.length > 0 && <span className="chip">{extra.claims.length} claims drafted</span>}
              {extra.results && <span className="chip">Results data attached</span>}
              <button type="button" className="small quiet" onClick={() => setExtra(null)}>Remove</button>
            </p>)}
        </form>
        {!mat && <Dropzone compact onRead={setMat} label="Start from files instead" />}
        {mat && <MaterialReview m={mat} applyLabel="Put this in the box above" onDiscard={() => setMat(null)}
          onApply={(x) => { if (x.text) setText(x.text); setExtra(x); setMat(null); setTimeout(() => document.getElementById('q')?.focus(), 0) }} />}
        <Err msg={a.error} />
      </section>

      {loading && <Loading />}
      {ov && (
        <ul className="facts" aria-label="Your totals">
          <li><span className="num">{ov.projects}</span><span className="l">{ov.projects === 1 ? 'project' : 'projects'}</span></li>
          <li><span className="num">{ov.ideas}</span><span className="l">{ov.ideas === 1 ? 'idea' : 'ideas'}</span></li>
          <li><span className="num">{ov.checks}</span><span className="l">{ov.checks === 1 ? 'finished check' : 'finished checks'}</span></li>
          {ov.running > 0 && <li><span className="num">{ov.running}</span><span className="l">running now</span></li>}
        </ul>
      )}

      <div className={`deskgrid${ready || !loaded ? ' solo' : ''}`}>
        <section className="card" aria-labelledby="rc">
          <h2 id="rc">Recent checks</h2>
          {ov && ov.recent.length === 0 && (
            <div className="empty">
              <svg viewBox="0 0 64 64" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><circle cx="30" cy="30" r="18" /><circle cx="30" cy="30" r="8" /><path d="M30 8v8M30 44v8M8 30h8M44 30h8M44 44l12 12" strokeLinecap="round" /></svg>
              <p style={{ margin: '.4rem auto' }}>Nothing checked yet. Paste an idea above to see your first report.</p>
            </div>
          )}
          <ul className="checks">
            {ov?.recent.map((r: any) => (
              <li key={r.report_id}>
                {r.status === 'done' && r.verdict
                  ? <Gauge value={r.overlap} color={VERDICT_COLOR[r.verdict]} size="3rem" />
                  : <span aria-hidden="true" />}
                <div style={{ minWidth: 0 }}>
                  <Link className="t" to={`/p/${r.project_id}/report/${r.report_id}`}>{r.idea}</Link>
                  <span className="s">
                    {r.status === 'done' ? (VERDICT_TITLE[r.verdict] || r.verdict) : r.status === 'failed' ? 'Failed: open it to resume' : r.status === 'cancelled' ? 'Cancelled' : r.progress || 'In progress'}
                    {' in '}{r.project}, version {r.version}
                  </span>
                </div>
                <span className="small muted">{fmtDate(r.at)}</span>
              </li>
            ))}
          </ul>
        </section>

        {loaded && !ready && (
          <section className="card" aria-labelledby="gr">
            <h2 id="gr">Get ready</h2>
            <ul className="todo">
              {todo.map((t) => (
                <li key={t.label} className={t.done ? 'done' : ''}>
                  <span className="dot" aria-hidden="true">{t.done ? '✓' : ''}</span>
                  <span>{t.label}{t.done && <span className="sr"> (done)</span>}
                    {!t.done && t.to && <><br /><Link to={t.to}>{t.cta}</Link></>}</span>
                </li>
              ))}
            </ul>
            {!hasModel && <p className="hint">Priorscope never claims an idea is proven novel; it shows evidence. That needs a model to read the papers.</p>}
          </section>
        )}
      </div>

      {ov && ov.checks > 0 && Object.keys(ov.verdicts).length > 0 && (
        <p className="hint" style={{ marginTop: '1rem' }}>
          Across your finished checks:{' '}
          {Object.entries(ov.verdicts).map(([k, n], i) => <span key={k}>{i > 0 && '; '}{String(n)} {VERDICT_TITLE[k]?.toLowerCase()}</span>)}.
        </p>
      )}
      <p className="small muted" style={{ marginTop: '1.2rem' }}>Your projects are on the <Link to="/projects">Projects</Link> page. <Badge kind="">Private to this computer</Badge></p>
    </>
  )
}
