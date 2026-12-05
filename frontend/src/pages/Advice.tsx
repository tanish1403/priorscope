import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { del, fmtDate, get, post, useLoad, usePoll } from '../api'
import { Badge, Confirm, Err, Loading, Note, VERDICT_KIND, VERDICT_TITLE, useAction } from '../ui'
import { Dropzone, Material, MaterialReview } from '../Material'

/* Research advice built on a finished report, and the review of the researcher's own results.
   Model text is always labelled; numbers, quotes and paper references were checked by the server. */

const STRATEGY: Record<string, string> = {
  change_setting: 'New setting', change_method: 'Different method', new_problem: 'New problem',
  combine: 'Combine lines of work', narrow: 'Narrower question',
}
const pct = (v?: number | null) => (v == null ? '' : `${Math.round(v * 100)}%`)

function PaperRef({ p }: { p: any }) {
  return <a href={`#paper-${p.n}`} title={p.title}>P{p.n}</a>
}
function PaperRefs({ list }: { list: any[] }) {
  return <>{list.map((p, i) => <span key={p.n}>{i > 0 && ', '}<PaperRef p={p} /></span>)}</>
}

/* ---------------------------------------------------------------- better directions */
export function Alternatives({ pid, rid, res, reload }: { pid: string; rid: string; res: any; reload: () => void }) {
  const a = useAction(), c = useAction()
  const alts = res.alternatives
  const { data: st, reload: reloadSt } = useLoad(() => (alts ? get(`/api/projects/${pid}/reports/${rid}/alternatives/status`) : Promise.resolve(null)), [pid, rid, !!alts])
  const running = !!st?.items?.some((x: any) => x.status === 'queued' || x.status === 'running')
  usePoll(reloadSt, 2000, running)
  const taken = res.overlap >= 0.5
  const check = (n: number) => c.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/alternatives/${n}/check`, {}); reloadSt(); reload() })
  const unchecked = (st?.items || []).filter((x: any) => x.status === 'not_checked').map((x: any) => x.n)
  const best = st?.ranking?.length ? st.ranking[0] : null
  const bestSt = best != null ? st.items[best] : null

  return (
    <section className={`card advice${taken ? ' urgent' : ''}`} aria-labelledby="alt-h">
      <h2 id="alt-h" className="sub">Better directions</h2>
      {!alts ? (
        <>
          <p>{taken
            ? 'Much of this idea is already published. Priorscope can propose alternative directions that keep your goal but step away from the closest papers, and then check each one the same way.'
            : 'Priorscope can propose alternative directions that keep your goal but move away from the closest papers, and then check each one the same way.'}</p>
          <p className="hint">The model uses the overlap of each claim and the verified quotes above. You decide which directions to check.</p>
          <button className="primary" disabled={a.busy} onClick={() => a.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/alternatives`); reload() })}>
            {a.busy ? 'Asking the model… this can take a minute' : 'Suggest better directions'}</button>
          <Err msg={a.error} />
        </>
      ) : (
        <>
          <p className="hint">{alts.label}{alts.dropped_references > 0 && ` ${alts.dropped_references} reference${alts.dropped_references === 1 ? '' : 's'} to papers that are not in this report ${alts.dropped_references === 1 ? 'was' : 'were'} removed.`}</p>
          {bestSt && (bestSt.overlap < (st.original_overlap ?? 1)
            ? <Note kind="ok" title="Least overlap so far:">
                “{alts.items[best].title}” at <strong>{pct(bestSt.overlap)}</strong> overlap, against {pct(st.original_overlap)} for your original idea ({VERDICT_TITLE[bestSt.verdict]?.toLowerCase()}). Ranked by code from the finished checks.
              </Note>
            : <Note kind="warn" title="No improvement yet:">
                none of the checked directions has less overlap than your original idea ({pct(st.original_overlap)}). Check the others, or ask for different directions below.
              </Note>)}
          {unchecked.length > 1 && (
            <p><button disabled={c.busy} onClick={() => c.run(async () => { for (const n of unchecked) await post(`/api/projects/${pid}/reports/${rid}/alternatives/${n}/check`, {}); reloadSt(); reload() })}>Check all {unchecked.length} directions</button>
              <span className="hint" style={{ marginLeft: '.6rem' }}>Each check searches and judges papers, like the one above.</span></p>
          )}
          <Err msg={c.error} />
          <ol className="alts">
            {alts.items.map((x: any, n: number) => {
              const s = st?.items?.[n]
              return (
                <li key={n} className={best === n && bestSt.overlap < (st.original_overlap ?? 1) ? 'best' : ''}>
                  <div className="alt-head">
                    <h3>{x.title}</h3>
                    <Badge kind="">{STRATEGY[x.strategy] || x.strategy}</Badge>
                  </div>
                  <p className="alt-idea">{x.idea}</p>
                  <dl className="alt-facts">
                    <dt>What changes</dt><dd>{x.what_changes}</dd>
                    {x.avoids.length > 0 && <><dt>Steps away from</dt><dd><PaperRefs list={x.avoids} /></dd></>}
                    <dt>Why it should differ</dt><dd>{x.why_distinct}</dd>
                    <dt>First experiment</dt><dd>{x.first_step}</dd>
                    <dt>Main risk</dt><dd>{x.risk}</dd>
                  </dl>
                  <div className="alt-status" aria-live="polite">
                    {!s || s.status === 'not_checked'
                      ? <button className="primary" disabled={c.busy} onClick={() => check(n)}>Check this direction</button>
                      : s.status === 'done'
                        ? <><Badge kind={VERDICT_KIND[s.verdict]}>{VERDICT_TITLE[s.verdict]}</Badge> <span className="small">{pct(s.overlap)} overlap, confidence {s.confidence}</span> <Link to={`/p/${pid}/report/${s.id}`}>Open its report</Link></>
                        : s.status === 'failed' || s.status === 'cancelled'
                          ? <><Badge kind="bad">Check {s.status}</Badge> <Link to={`/p/${pid}/report/${s.id}`}>Open it to resume</Link></>
                          : <><Badge kind="info">Checking</Badge> <span className="small muted">{s.progress || 'queued'}</span></>}
                    {x.idea_id && <Link className="small" to={`/p/${pid}/idea/${x.idea_id}`}>Saved as an idea</Link>}
                  </div>
                </li>
              )
            })}
          </ol>
          <button className="small" disabled={a.busy} onClick={() => a.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/alternatives`); reload() })}>
            {a.busy ? 'Asking the model…' : 'Suggest different directions'}</button>
          <Err msg={a.error} />
        </>
      )}
      {res.suggestions && (
        <details style={{ marginTop: '1rem' }}><summary>Earlier differentiators</summary>
          <Note kind="warn">{res.suggestions.label}</Note>
          <ul>{res.suggestions.differentiators.map((d: any, i: number) => <li key={i}><strong>{d.idea}.</strong> {d.why}</li>)}</ul>
          <p><strong>First experiment:</strong> {res.suggestions.first_experiment}</p>
        </details>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- benchmarks */
export function Benchmarks({ pid, rid, res, reload }: { pid: string; rid: string; res: any; reload: () => void }) {
  const a = useAction()
  const b = res.benchmarks
  return (
    <section className="card advice" aria-labelledby="bm-h">
      <h2 id="bm-h" className="sub">Benchmarks these papers report</h2>
      {!b ? (
        <>
          <p>The datasets, metrics and scores the closest papers report: what your results will be compared with.</p>
          <button disabled={a.busy} onClick={() => a.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/benchmarks`); reload() })}>
            {a.busy ? 'Reading the papers…' : 'Find their benchmarks'}</button>
          <Err msg={a.error} />
        </>
      ) : b.results.length === 0 ? (
        <p className="muted">No result with a number could be verified in these papers’ text{b.dropped ? ` (${b.dropped} model rows failed the check)` : ''}. Abstracts often leave numbers out; full text helps.</p>
      ) : (
        <>
          <p className="hint">{b.label}{b.dropped > 0 && ` ${b.dropped} row${b.dropped === 1 ? '' : 's'} failed the check and ${b.dropped === 1 ? 'is' : 'are'} not shown.`}</p>
          <p className="chips"><span className="small muted">Datasets:</span> {b.datasets.map((d: any) => <Badge key={d.name} kind="">{d.name} ({d.papers} paper{d.papers === 1 ? "" : "s"})</Badge>)}
            <span className="small muted" style={{ marginLeft: '.6rem' }}>Metrics:</span> {b.metrics.map((d: any) => <Badge key={d.name} kind="">{d.name} ({d.papers} paper{d.papers === 1 ? "" : "s"})</Badge>)}</p>
          <table><thead><tr><th>Paper</th><th>Dataset</th><th>Metric</th><th>Value</th><th>Where it says so</th></tr></thead><tbody>
            {b.results.map((r: any, i: number) => (
              <tr key={i}><td><PaperRef p={r.paper} /></td><td>{r.dataset}</td><td>{r.metric}</td><td className="num-cell">{r.value}</td>
                <td><span className="quote"><q>{r.quote}</q></span></td></tr>
            ))}
          </tbody></table>
        </>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- related work */
function citeText(w: any) {
  const refs = w.cited.map((c: any) => `[P${c.n}] ${(c.authors || []).slice(0, 3).join(', ')}${(c.authors || []).length > 3 ? ' et al.' : ''} (${c.year || 'n.d.'}). ${c.title}. ${c.url || ''}`.trim())
  return w.paragraphs.join('\n\n') + '\n\nReferences\n' + refs.join('\n') + '\n'
}
export function RelatedWork({ pid, rid, res, reload }: { pid: string; rid: string; res: any; reload: () => void }) {
  const a = useAction()
  const [copied, setCopied] = useState(false)
  const w = res.related_work
  const linked = (t: string) => t.split(/(\[P\d+\])/g).map((part, i) => {
    const m = /^\[P(\d+)\]$/.exec(part)
    return m ? <a key={i} href={`#paper-${m[1]}`}>{part}</a> : <span key={i}>{part}</span>
  })
  return (
    <section className="card advice" aria-labelledby="rw-h">
      <h2 id="rw-h" className="sub">Related-work draft</h2>
      {!w ? (
        <>
          <p>A first draft of the related-work section for your paper, written only from the verified quotes above, with citations you can check.</p>
          <button disabled={a.busy} onClick={() => a.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/related-work`); reload() })}>
            {a.busy ? 'Writing…' : 'Draft related work'}</button>
          <Err msg={a.error} />
        </>
      ) : (
        <>
          {w.unverified_numbers.length > 0
            ? <Note kind="warn" title="Check these numbers:">{w.unverified_numbers.join(', ')} {w.unverified_numbers.length === 1 ? 'does' : 'do'} not appear in the papers’ text.</Note>
            : <p className="hint">{w.label}</p>}
          <div className="draft">{w.paragraphs.map((t: string, i: number) => <p key={i}>{linked(t)}</p>)}</div>
          <div className="row">
            <button onClick={async () => { try { await navigator.clipboard.writeText(citeText(w)); setCopied(true); setTimeout(() => setCopied(false), 2500) } catch { setCopied(false) } }}>
              {copied ? 'Copied' : 'Copy text and references'}</button>
            <a className="btn" href={`/api/projects/${pid}/reports/${rid}/export?format=bibtex`} download>BibTeX</a>
            <button className="small" disabled={a.busy} onClick={() => a.run(async () => { await post(`/api/projects/${pid}/reports/${rid}/related-work`); reload() })}>{a.busy ? 'Writing…' : 'Write again'}</button>
          </div>
          <span className="sr" aria-live="polite">{copied ? 'Copied to the clipboard' : ''}</span>
          {w.removed_citations > 0 && <p className="hint">{w.removed_citations} citation{w.removed_citations === 1 ? '' : 's'} to papers not in this report {w.removed_citations === 1 ? 'was' : 'were'} removed.</p>}
          <Err msg={a.error} />
        </>
      )}
    </section>
  )
}

/* ---------------------------------------------------------------- the researcher's results */
const EFFORT: Record<string, 'ok' | 'warn' | 'bad'> = { small: 'ok', medium: 'warn', large: 'bad' }
const PRIORITY: Record<string, 'bad' | 'warn' | 'info'> = { high: 'bad', medium: 'warn', low: 'info' }

function Review({ e, pid, iid, onChanged }: { e: any; pid: string; iid: string; onChanged: () => void }) {
  const r = e.review
  const [answers, setAnswers] = useState('')
  const [confirm, setConfirm] = useState(false)
  const a = useAction(), d = useAction()
  const base = `/api/projects/${pid}/ideas/${iid}/results`
  const review = (id: number) => a.run(async () => { await post(`${base}/${id}/review`); onChanged() })
  return (
    <article className="card resultentry" aria-labelledby={`re-${e.id}`}>
      <div className="topline">
        <h3 id={`re-${e.id}`} style={{ margin: 0 }}>{e.title || `Results ${e.id}`}{e.parent_id && <span className="muted small"> (adds details to an earlier entry)</span>}</h3>
        <span className="small muted">{fmtDate(e.created_at)}</span>
      </div>
      <details><summary>Your results as entered</summary><pre>{e.text}</pre></details>
      {e.metrics.length > 0 && <p className="chips"><span className="small muted">Numbers read by code:</span> {e.metrics.map((m: any, i: number) => <Badge key={i} kind="">{m.name} {m.raw}</Badge>)}</p>}
      <ul className="checklist" aria-label="What your results cover (checked by rules, not by the model)">
        {e.checklist.map((c: any) => <li key={c.id} className={c.ok ? 'ok' : ''}><span aria-hidden="true">{c.ok ? '✓' : '○'}</span> {c.label}<span className="sr">{c.ok ? ': mentioned' : ': not mentioned'}</span></li>)}
      </ul>

      {!r ? (
        <div className="row"><button className="primary" disabled={a.busy} onClick={() => review(e.id)}>{a.busy ? 'Reviewing… this can take a minute' : 'Review these results'}</button></div>
      ) : (
        <>
          <h4>Assessment</h4>
          <p>{r.assessment}</p>
          {r.unverified_numbers.length > 0 && <Note kind="warn" title="Check these numbers:">{r.unverified_numbers.join(', ')} {r.unverified_numbers.length === 1 ? 'is' : 'are'} not in your results or the papers.</Note>}
          {r.comparisons.length > 0 && (<>
            <h4>Against the closest papers</h4>
            <table><thead><tr><th>Metric</th><th>Dataset</th><th>Yours</th><th>Reported</th><th>Paper</th><th>Note</th></tr></thead><tbody>
              {r.comparisons.map((c: any, i: number) => <tr key={i}><td>{c.metric}</td><td>{c.dataset}</td><td className="num-cell">{c.yours}</td><td className="num-cell">{c.reported}</td>
                <td>{e.report_id ? <Link to={`/p/${pid}/report/${e.report_id}#paper-${c.paper.n}`} title={c.paper.title}>P{c.paper.n}</Link> : `P${c.paper.n}`}</td><td>{c.note}</td></tr>)}
            </tbody></table>
            <p className="hint">Only comparisons whose two numbers were found, in your text and in a verified quote, are shown{r.dropped_comparisons > 0 ? `; ${r.dropped_comparisons} other${r.dropped_comparisons === 1 ? '' : 's'} failed that check` : ''}.</p>
          </>)}
          {r.missing.length > 0 && (<>
            <h4>Missing for a sound judgement</h4>
            <ul className="plain">{r.missing.map((m: any, i: number) => <li key={i}><Badge kind={PRIORITY[m.priority]}>{m.priority}</Badge> <strong>{m.item}.</strong> {m.why}</li>)}</ul>
          </>)}
          {r.improvements.length > 0 && (<>
            <h4>What to do next</h4>
            <ol className="improve">{r.improvements.map((m: any, i: number) => (
              <li key={i}><strong>{m.action}</strong> <Badge kind={EFFORT[m.effort]}>{m.effort} effort</Badge>
                <br /><span>{m.why} {m.expected_effect}</span>
                <span className="small muted"> {m.based_on.length ? <>Based on {m.based_on.map((p: any) => `P${p.n}`).join(', ')}.</> : 'The model’s own suggestion.'}</span></li>
            ))}</ol>
          </>)}
          <p className="hint">{r.label.replace(/ Numbers not found.*$/, '')}</p>
          {r.questions.length > 0 && (
            <form className="answers" onSubmit={(ev) => { ev.preventDefault(); a.run(async () => {
              const n = await post(base, { title: `${e.title || `Results ${e.id}`}, with more details`, parent_id: e.id,
                text: `${e.text}\n\nMore details:\n${answers}` })
              await post(`${base}/${n.id}/review`); setAnswers(''); onChanged()
            }) }}>
              <h4>The reviewer asks</h4>
              <ul className="plain">{r.questions.map((q: string, i: number) => <li key={i}>{q}</li>)}</ul>
              <label htmlFor={`ans-${e.id}`}>Your answers</label>
              <textarea id={`ans-${e.id}`} value={answers} onChange={(ev) => setAnswers(ev.target.value)} required minLength={3}
                placeholder={r.questions.map((q: string) => `${q}\n`).join('')} />
              <div className="row" style={{ marginTop: '.5rem' }}>
                <button className="primary" disabled={a.busy || answers.trim().length < 3}>{a.busy ? 'Reviewing…' : 'Add details and review again'}</button>
                <span className="hint">Saved as a new entry, so you keep both reviews.</span>
              </div>
            </form>
          )}
        </>
      )}
      <Err msg={a.error} />
      <div className="row end" style={{ marginTop: '.4rem' }}>
        {r && <button className="small" disabled={a.busy} onClick={() => review(e.id)}>Review again</button>}
        <button className="small danger quiet" onClick={() => setConfirm(true)}>Delete</button>
      </div>
      <Err msg={d.error} />
      <Confirm open={confirm} title="Delete these results?" danger confirmLabel="Delete results" disabled={d.busy} onCancel={() => setConfirm(false)}
        onConfirm={() => d.run(async () => { await del(`${base}/${e.id}`); setConfirm(false); onChanged() })}>
        <p>The results text and its review are removed for good. Entries that added details to it stay.</p>
      </Confirm>
    </article>
  )
}

function Trend({ entries }: { entries: any[] }) {
  // Numbers read by code, per metric name, across entries in the order they were added.
  const names = Array.from(new Set(entries.flatMap((e) => e.metrics.map((m: any) => m.name))))
    .filter((n) => entries.filter((e) => e.metrics.some((m: any) => m.name === n)).length >= 2).slice(0, 8)
  if (names.length === 0) return null
  return (
    <details className="card flat"><summary>Your numbers over time ({names.length} metric{names.length === 1 ? '' : 's'})</summary>
      <table><thead><tr><th>Entry</th>{names.map((n) => <th key={n}>{n}</th>)}</tr></thead><tbody>
        {entries.map((e) => <tr key={e.id}><td>{e.title || `Results ${e.id}`}</td>
          {names.map((n) => <td key={n} className="num-cell">{e.metrics.find((m: any) => m.name === n)?.raw ?? ''}</td>)}</tr>)}
      </tbody></table>
    </details>
  )
}

export function ResultsPanel({ pid, iid, prefill = '' }: { pid: string; iid: string; prefill?: string }) {
  const base = `/api/projects/${pid}/ideas/${iid}/results`
  const { data, error, loading, reload } = useLoad(() => get(base), [pid, iid])
  const [title, setTitle] = useState(''), [text, setText] = useState('')
  const [mat, setMat] = useState<Material | null>(null)
  useEffect(() => { if (prefill) { setText(prefill); setTitle((t) => t || 'From uploaded files') } }, [prefill])
  const a = useAction()
  const entries = data?.entries || []
  return (
    <section aria-labelledby="res-h" className="resultspanel">
      <h2 id="res-h">Your results</h2>
      <p className="muted">Paste what your experiments gave you: metrics, a results table or a training log. Priorscope reads the numbers, checks what is missing and suggests what to do next{data?.report_id ? ', compared with the papers in your latest report' : ''}.</p>
      {!loading && !data?.report_id && <Note title="Tip:">Run a check of this idea first, then the review can compare your numbers with the closest papers.</Note>}
      {data?.report_id && !data.benchmarks && <p className="hint">For comparisons with reported scores, open the <Link to={`/p/${pid}/report/${data.report_id}`}>latest report</Link> and press <strong>Find their benchmarks</strong>.</p>}
      <form className="card" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
        const n = await post(base, { title, text }); setTitle(''); setText(''); reload()
        await post(`${base}/${n.id}/review`); reload()
      }) }}>
        {!mat && <Dropzone compact onRead={setMat} label="Fill from a file" hint="Excel or CSV sheets, a notebook with its outputs, or a paper or report with a results section. Tables and numbers are read by code." />}
        {mat && <MaterialReview m={mat} want="data" applyLabel="Put this in Results" onDiscard={() => setMat(null)}
          onApply={(x) => { setText(text.trim() ? `${text.trim()}\n\n${x.results}` : x.results); if (!title) setTitle(mat.files.map((f) => f.name).join(', ').slice(0, 200)); setMat(null) }} />}
        <label htmlFor="rtitle">Name (optional)</label>
        <input id="rtitle" type="text" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="For example: first run on nuScenes" />
        <label htmlFor="rtext">Results</label>
        <textarea id="rtext" className="code" value={text} onChange={(e) => setText(e.target.value)} required minLength={5} maxLength={20000}
          placeholder={'AbsRel: 0.140 on nuScenes test, one run\nRMSE = 4.1\n\n| Model | AbsRel |\n|---|---|\n| ours | 0.140 |\n| baseline | 0.160 |'} />
        <p className="hint">Say which dataset and split, what you compared against, and how many runs. The review asks for what is missing.</p>
        <Err msg={a.error} />
        <button className="primary" disabled={a.busy || text.trim().length < 5}>{a.busy ? 'Saving and reviewing…' : 'Save and review'}</button>
      </form>
      {loading && <Loading />}<Err msg={error} />
      <Trend entries={entries} />
      {[...entries].reverse().map((e: any) => <Review key={e.id} e={e} pid={pid} iid={iid} onChanged={reload} />)}
    </section>
  )
}
