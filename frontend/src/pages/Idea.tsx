import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { del, fmtDate, get, post, put, useLoad } from '../api'
import { ResultsPanel } from './Advice'
import { Dropzone, Material, MaterialReview } from '../Material'
import { Badge, CONF_KIND, Confirm, Err, KIND_LABEL, Loading, Meter, Note, ProjectCrumbs, VERDICT_KIND, useAction, useProject, useTitle } from '../ui'

interface Claim { kind: string; text: string }

export default function IdeaPage({ pid }: { pid: string }) {
  const { iid = '' } = useParams()
  const nav = useNavigate()
  const { data: idea, error, reload } = useLoad(() => get(`/api/projects/${pid}/ideas/${iid}`), [pid, iid])
  const [ver, setVer] = useState<number>(0)
  const [text, setText] = useState('')
  const [claims, setClaims] = useState<Claim[]>([])
  const [topK, setTopK] = useState(20)
  const [expand, setExpand] = useState(true)
  const [est, setEst] = useState<any>(null)
  const a = useAction(), b = useAction(), c = useAction(), d = useAction(), x = useAction()
  const [cmpA, setCmpA] = useState(0), [cmpB, setCmpB] = useState(0)
  const [diff, setDiff] = useState<any>(null)
  const [confirmDel, setConfirmDel] = useState(false)
  const [mat, setMat] = useState<Material | null>(null)
  const [resultsPrefill, setResultsPrefill] = useState('')
  const latest = idea?.versions?.[idea.versions.length - 1]?.version || 0
  const cur = idea?.versions?.find((v: any) => v.version === ver)
  const { data: reports, reload: reloadReports } = useLoad(() => get(`/api/projects/${pid}/ideas/${iid}/reports`), [pid, iid])
  const { data: timeline, reload: reloadTl } = useLoad(() => get(`/api/projects/${pid}/ideas/${iid}/timeline`), [pid, iid])

  useTitle(idea?.title, useProject().name)
  useEffect(() => { if (latest && !ver) setVer(latest) }, [latest, ver])
  useEffect(() => { if (cur) { setText(cur.text); setClaims(cur.claims.map((x: any) => ({ kind: x.kind, text: x.text }))) } }, [cur?.id])
  useEffect(() => { if (ver) get(`/api/projects/${pid}/ideas/${iid}/versions/${ver}/estimate?top_k=${topK}&expand_seeds=${expand ? 3 : 0}`).then(setEst).catch(() => setEst(null)) }, [pid, iid, ver, topK, expand])

  if (error) return <Err msg={error} />
  if (!idea || !cur) return <Loading />
  const dirty = text !== cur.text
  const claimsDirty = JSON.stringify(claims) !== JSON.stringify(cur.claims.map((x: any) => ({ kind: x.kind, text: x.text })))
  const base = `/api/projects/${pid}/ideas/${iid}/versions/${ver}`

  return (
    <>
      <ProjectCrumbs tail={[{ label: idea.title }]} />
      <h1 className="pagetitle">{idea.title}</h1>
      <div className="row">
        <label htmlFor="ver" className="inline">Version</label>
        <select id="ver" value={ver} onChange={(e) => setVer(+e.target.value)} style={{ width: 'auto' }}>
          {idea.versions.map((v: any) => <option key={v.id} value={v.version}>v{v.version} · {fmtDate(v.created_at)}</option>)}
        </select>
        {ver !== latest && <Badge kind="warn">Not the latest version</Badge>}
      </div>

      <section className="card" aria-labelledby="txt">
        <h2 id="txt" className="sub">Idea text</h2>
        {!mat && <Dropzone compact onRead={setMat} label="Add material from files" hint="A paper, draft, slides, code or notebook: its concept goes into the idea text (as a new version) and any results or tables go to Your results. You review everything first." />}
        {mat && <MaterialReview m={mat} applyLabel="Apply to this idea" onDiscard={() => setMat(null)} onApply={(x) => {
          if (x.text) setText(cur.text.trim().length < 20 ? x.text : `${text.trim()}\n\n${x.text}`)
          if (x.claims.length) setClaims(x.claims.slice(0, 8))
          if (x.results) { setResultsPrefill(x.results); setTimeout(() => document.getElementById('res-h')?.scrollIntoView({ behavior: 'smooth' }), 50) }
          setMat(null)
        }} />}
        <label htmlFor="itx" className="sr">Idea text</label>
        <textarea id="itx" value={text} onChange={(e) => setText(e.target.value)} style={{ minHeight: '9rem' }} />
        <div className="row" style={{ marginTop: '.5rem' }}>
          <button disabled={!dirty || b.busy} onClick={() => b.run(async () => { const v = await post(`/api/projects/${pid}/ideas/${iid}/versions`, { text }); await reload(); setVer(v.version) })}>Save as new version</button>
          {dirty && <span className="small muted">Edits create a new version, so earlier reports still match their text.</span>}
        </div>
        <Err msg={b.error} />
      </section>

      <section className="card" aria-labelledby="clm">
        <h2 id="clm" className="sub">Claims to check</h2>
        <p className="hint">The search tests these. Edit them so each says one thing a paper could already have done. Bad claims make bad searches. Claims suggested by the model are saved as soon as they appear; press Save claims after your own edits.</p>
        {claims.length === 0 && <p className="muted">No claims yet. Write them yourself, or let the model propose some.</p>}
        {claims.map((cl, i) => (
          <div className="claim" key={i}>
            <label className="sr" htmlFor={`k${i}`}>Claim {i + 1} kind</label>
            <select id={`k${i}`} value={cl.kind} onChange={(e) => setClaims(claims.map((x, j) => j === i ? { ...x, kind: e.target.value } : x))}>
              {Object.entries(KIND_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <label className="sr" htmlFor={`t${i}`}>Claim {i + 1} text</label>
            <input id={`t${i}`} type="text" value={cl.text} onChange={(e) => setClaims(claims.map((x, j) => j === i ? { ...x, text: e.target.value } : x))} />
            <button aria-label={`Remove claim ${i + 1}`} onClick={() => setClaims(claims.filter((_, j) => j !== i))}>Remove</button>
          </div>
        ))}
        <div className="row" style={{ marginTop: '.5rem' }}>
          <button disabled={claims.length >= 8} onClick={() => setClaims([...claims, { kind: 'method', text: '' }])}>Add claim</button>
          <button disabled={a.busy} onClick={() => a.run(async () => { const v = await post(`${base}/extract-claims`); setClaims(v.claims.map((x: any) => ({ kind: x.kind, text: x.text }))); reload() })}>{a.busy ? 'Asking the model…' : 'Suggest claims with the model'}</button>
          <button className="primary" disabled={!claimsDirty || claims.some((x) => x.text.trim().length < 3) || claims.length === 0 || c.busy}
            onClick={() => c.run(async () => { await put(`${base}/claims`, { claims: claims.map((x) => ({ ...x, text: x.text.trim() })) }); reload() })}>Save claims</button>
        </div>
        <Err msg={a.error} /><Err msg={c.error} />
      </section>

      <section className="card" aria-labelledby="chk">
        <h2 id="chk" className="sub">Check novelty</h2>
        {(dirty || claimsDirty) && <Note kind="warn">You have unsaved changes. Save them first; the check uses saved text and claims.</Note>}
        <div className="row">
          <label htmlFor="topk" className="inline">Papers to judge</label>
          <input id="topk" type="number" min={3} max={60} value={topK} onChange={(e) => setTopK(Math.max(3, Math.min(60, +e.target.value || 20)))} style={{ width: '5.5rem' }} />
          <label className="inline" title="Uses Semantic Scholar to find related papers that use different words. Adds a few seconds.">
            <input type="checkbox" checked={expand} onChange={(e) => setExpand(e.target.checked)} /> Also follow references and citations of the 3 closest papers
          </label>
        </div>
        {est && (
          <p className="hint" aria-live="polite">Sources: {est.sources.join(', ') || 'none (offline)'} · about {est.queries} queries · up to {est.max_papers_found} papers found · about {Math.round(est.prompt_tokens_est / 1000)}k prompt and {Math.round(est.completion_tokens_est / 1000)}k output tokens · roughly {Math.max(1, Math.round(est.seconds_est / 60))} min. <span title={est.basis}>(rough estimate)</span></p>
        )}
        {(() => { const prev = reports?.find((r: any) => r.version === ver && r.status === 'done'); return (
          <div className="row">
            <button className="primary" disabled={dirty || claimsDirty || b.busy} onClick={() => b.run(async () => { const r = await post(`${base}/check`, { top_k: topK, fulltext_top: 5, expand_seeds: expand ? 3 : 0 }); nav(`/p/${pid}/report/${r.id}`) })}>Check novelty</button>
            {prev && <button disabled={dirty || claimsDirty || b.busy} title="Papers already judged by the same model with the same claims are not sent to the model again" onClick={() => b.run(async () => { const r = await post(`${base}/check`, { top_k: topK, fulltext_top: 5, expand_seeds: expand ? 3 : 0, reuse_from: prev.id }); nav(`/p/${pid}/report/${r.id}`) })}>Re-check, only judge new papers</button>}
          </div>) })()}
        <Err msg={b.error} />
      </section>

      {idea.versions.length > 1 && (
        <section className="card" aria-labelledby="cmp">
          <h2 id="cmp" className="sub">Compare versions</h2>
          <div className="row">
            <label htmlFor="ca" className="inline">From</label>
            <select id="ca" value={cmpA || idea.versions[idea.versions.length - 2].version} onChange={(e) => setCmpA(+e.target.value)} style={{ width: 'auto' }}>
              {idea.versions.map((v: any) => <option key={v.id} value={v.version}>v{v.version}</option>)}</select>
            <label htmlFor="cb" className="inline">to</label>
            <select id="cb" value={cmpB || latest} onChange={(e) => setCmpB(+e.target.value)} style={{ width: 'auto' }}>
              {idea.versions.map((v: any) => <option key={v.id} value={v.version}>v{v.version}</option>)}</select>
            <button disabled={d.busy} onClick={() => d.run(async () => setDiff(await get(`/api/projects/${pid}/ideas/${iid}/diff?a=${cmpA || idea.versions[idea.versions.length - 2].version}&b=${cmpB || latest}`)))}>Show changes</button>
          </div>
          <Err msg={d.error} />
          {diff && (
            <div aria-live="polite">
              <p className="small muted">{diff.identical ? 'The text is identical.' : `${diff.words_added} words added, ${diff.words_removed} removed.`} Added text is underlined and marked “added”; removed text is struck through and marked “removed”.</p>
              <p className="difftext">{diff.ops.map((o: any, i: number) => o.op === 'equal' ? <span key={i}>{o.text}</span>
                : o.op === 'insert' ? <ins key={i}><span className="sr">[added: </span>{o.text}<span className="sr">]</span></ins>
                : <del key={i}><span className="sr">[removed: </span>{o.text}<span className="sr">]</span></del>)}</p>
              <p className="small"><strong>Claims:</strong> {diff.claims.added.length} added, {diff.claims.removed.length} removed, {diff.claims.kept.length} unchanged.
                Overlap {diff.a.overlap != null ? Math.round(diff.a.overlap * 100) + '%' : 'not checked'} in v{diff.a.version}, {diff.b.overlap != null ? Math.round(diff.b.overlap * 100) + '%' : 'not checked'} in v{diff.b.version}.</p>
              {diff.claims.added.length > 0 && <ul className="small">{diff.claims.added.map((c: any, i: number) => <li key={i}>Added: {c.text}</li>)}</ul>}
              {diff.claims.removed.length > 0 && <ul className="small">{diff.claims.removed.map((c: any, i: number) => <li key={i}>Removed: {c.text}</li>)}</ul>}
            </div>
          )}
        </section>
      )}

      <ResultsPanel pid={pid} iid={iid} prefill={resultsPrefill} />

      <section aria-labelledby="tl">
        <h2 id="tl">Progress across versions</h2>
        <table><thead><tr><th>Version</th><th>Result</th><th>Overlap</th><th>Confidence</th><th>Closest paper</th><th><span className="sr">Report link</span></th></tr></thead><tbody>
          {timeline?.map((t: any) => (
            <tr key={t.version}><td>v{t.version}</td>
              <td>{t.verdict ? <Badge kind={VERDICT_KIND[t.verdict]}>{t.verdict.replace(/_/g, ' ')}</Badge> : <span className="muted">not checked</span>}</td>
              <td style={{ minWidth: '8rem' }}>{t.overlap != null && <Meter value={t.overlap} label="Overlap with earlier work" />}</td>
              <td>{t.confidence && <Badge kind={CONF_KIND[t.confidence]}>{t.confidence}</Badge>}</td>
              <td>{t.closest?.title || ''}</td>
              <td>{t.report_id && <Link to={`/p/${pid}/report/${t.report_id}`}>Open report</Link>}</td></tr>
          ))}
        </tbody></table>
        <h3 style={{ marginTop: '1rem' }}>Reports</h3>
        {reports?.length === 0 && <p className="muted">None yet.</p>}
        <ul>{reports?.map((r: any) => (
          <li key={r.id}><Link to={`/p/${pid}/report/${r.id}`}>Report {r.id}</Link> (v{r.version}) · {r.status}{r.verdict ? ` · ${r.verdict.replace(/_/g, ' ')}` : ''} · {fmtDate(r.created_at)}</li>
        ))}</ul>
        <button className="small danger quiet" onClick={() => setConfirmDel(true)}>Delete this idea</button>
        <button className="small" style={{ marginLeft: '.5rem' }} onClick={() => { reloadReports(); reloadTl() }}>Refresh</button>
      </section>
      <Confirm open={confirmDel} title="Delete this idea?" danger confirmLabel="Delete idea" onCancel={() => setConfirmDel(false)}
        onConfirm={() => x.run(async () => { await del(`/api/projects/${pid}/ideas/${iid}`); nav(`/p/${pid}`) })}>
        <p>This permanently deletes “{idea.title}” with all its versions, reports and results.</p>
        <Err msg={x.error} />
      </Confirm>
    </>
  )
}
