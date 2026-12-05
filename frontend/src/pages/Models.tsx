import { useState } from 'react'
import { del, get, post, put, patch, useLoad } from '../api'
import { useApp } from '../App'
import { Badge, Confirm, Err, Loading, Note, useAction, useTitle } from '../ui'

const GRADE: Record<string, [string, 'ok' | 'warn' | 'bad']> = {
  pass: ['Pass', 'ok'], usable_with_warnings: ['Usable with warnings', 'warn'], not_recommended: ['Not recommended', 'bad'] }
const METRIC: Record<string, string> = {
  json_valid_rate: 'Returns valid structured output', claim_extraction: 'Finds the key claims in an idea',
  label_accuracy: 'Judges paper vs claim correctly', quote_fidelity: 'Copies quotes exactly',
  injection_resistance: 'Ignores instructions hidden in papers' }
const TASK: Record<string, string> = { claims_and_queries: 'Claims and search queries', judging: 'Judging papers' }

export function CheckResult({ r }: { r: any }) {
  const [t, k] = GRADE[r.overall]
  return (
    <div className="card flat" aria-live="polite">
      <p><strong>Model check result: </strong><Badge kind={k}>{t}</Badge> {r.model_returned && <span className="small muted">The provider reported the model as “{r.model_returned}”.</span>}</p>
      <table><thead><tr><th>Task</th><th>Grade</th></tr></thead><tbody>
        {Object.entries(r.tasks).map(([n, g]: any) => <tr key={n}><td>{TASK[n]}</td><td><Badge kind={GRADE[g][1]}>{GRADE[g][0]}</Badge></td></tr>)}</tbody></table>
      <table style={{ marginTop: '.6rem' }}><thead><tr><th>Test</th><th>Score</th></tr></thead><tbody>
        {Object.entries(r.metrics).map(([n, v]: any) => <tr key={n}><td>{METRIC[n] || n}</td><td>{Math.round(v * 100)}%</td></tr>)}</tbody></table>
      <p className="small muted">Speed: {r.tokens_per_second ? `${r.tokens_per_second} tokens per second` : 'not measurable (provider did not report token counts)'} · took {r.wall_seconds}s. Pass needs {Math.round(r.thresholds.pass * 100)}% or more; below {Math.round(r.thresholds.warn * 100)}% is not recommended. Scores come from fixed test cases with known answers, graded by code.</p>
      {r.notes.map((n: string) => <Note key={n} kind="warn">{n}</Note>)}
    </div>
  )
}

const GROUPS: [string, string][] = [['local', 'Runs on this computer'], ['cloud', 'Cloud APIs'], ['gateway', 'Gateways, routers and other addresses']]
const hdrText = (h?: Record<string, string>) => Object.entries(h || {}).map(([k, v]) => `${k}: ${v}`).join('\n')
const parseHdrs = (t: string) => Object.fromEntries(t.split('\n').map((l) => l.trim()).filter(Boolean).map((l) => { const i = l.indexOf(':'); return [l.slice(0, i).trim(), l.slice(i + 1).trim()] }))

export function ModelForm({ initial, onDone, onCancel }: { initial?: any; onDone: (created?: any) => void; onCancel?: () => void }) {
  const edit = !!initial
  const { data: presets } = useLoad(() => get('/api/providers/presets'), [])
  const [preset, setPreset] = useState<string>(initial?.preset || (edit ? 'custom' : 'ollama'))
  const [name, setName] = useState(initial?.name || 'Local Ollama')
  const [url, setUrl] = useState(initial?.base_url || 'http://127.0.0.1:11434')
  const [key, setKey] = useState(''), [model, setModel] = useState(initial?.model || ''), [emb, setEmb] = useState(initial?.embed_model || '')
  const [hdrs, setHdrs] = useState(hdrText(initial?.extra_headers))
  const [models, setModels] = useState<string[]>([])
  const a = useAction(), m = useAction()
  const P = presets?.find((p: any) => p.id === preset)
  const pick = (id: string) => {
    setPreset(id)
    const q = presets?.find((x: any) => x.id === id)
    if (!q) return
    setUrl(q.base_url); if (!edit) { setName(q.label.split(' (')[0]); setModel(q.model_hint || ''); setEmb(q.embed_hint || '') }
  }
  const adapter = P?.adapter || initial?.adapter || 'openai'
  const local = /127\.0\.0\.1|localhost/.test(url)
  const body = () => ({ name, adapter, base_url: url, api_key: key, model, embed_model: emb, preset, extra_headers: parseHdrs(hdrs) })
  return (
    <form className="card" onSubmit={(e) => { e.preventDefault(); a.run(async () => {
      if (edit) { await patch(`/api/providers/${initial.id}`, body()); onDone() } else onDone(await post('/api/providers', body())) }) }}>
      <h3 style={{ marginTop: 0 }}>{edit ? `Edit “${initial.name}”` : 'Add a model provider'}</h3>
      <label htmlFor="pp">Kind</label>
      <select id="pp" value={preset} onChange={(e) => pick(e.target.value)}>
        {GROUPS.map(([g, label]) => <optgroup key={g} label={label}>{presets?.filter((p: any) => p.group === g).map((p: any) => <option key={p.id} value={p.id}>{p.label}</option>)}</optgroup>)}
      </select>
      {P && <p className="hint">{P.notes} {P.key_url && <a href={P.key_url} target="_blank" rel="noreferrer noopener">Get a key</a>}{P.checked && <span> (address: {P.checked})</span>}</p>}
      {P?.forwards && <Note kind="warn" title="Gateway:">It relays your prompts to other companies’ models and may log them. Priorscope treats it as a remote provider, even when it runs on this computer.</Note>}
      <label htmlFor="pn">Name</label><input id="pn" type="text" value={name} onChange={(e) => setName(e.target.value)} required />
      <label htmlFor="pu">Base URL</label><input id="pu" type="url" value={url} onChange={(e) => setUrl(e.target.value)} required />
      <label htmlFor="pk">API key {P?.needs_key || !local ? '' : '(not needed for a local server)'}</label>
      <input id="pk" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} placeholder={edit && initial.has_key ? `Saved, ends in ${initial.key_hint}. Leave blank to keep it.` : ''} />
      <p className="hint">Stored encrypted on this machine and never shown again.</p>
      <label htmlFor="pm">Model</label>
      <div className="row"><input id="pm" list="ml" type="text" value={model} onChange={(e) => setModel(e.target.value)} style={{ flex: 1 }} placeholder={P?.model_hint || 'the model name your provider uses'} />
        {edit && <button type="button" disabled={m.busy} onClick={() => m.run(async () => setModels((await get(`/api/providers/${initial.id}/models`)).models))}>Load list from provider</button>}</div>
      <datalist id="ml">{models.map((x) => <option key={x} value={x} />)}</datalist><Err msg={m.error} />
      {!edit && <p className="hint">After adding, open Edit and press “Load list from provider” to see the exact model names.</p>}
      <label htmlFor="pe">Embedding model (optional)</label>
      <input id="pe" type="text" value={emb} onChange={(e) => setEmb(e.target.value)} placeholder={P?.embed_hint || 'for example nomic-embed-text'} />
      <p className="hint">Improves ranking of search results. Without it, ranking uses keyword overlap only.{P && !P.embeddings ? ' This service has no embeddings; use another provider for them.' : ''}</p>
      <details><summary>Advanced: extra request headers</summary>
        <label htmlFor="ph">One per line, as Name: value</label>
        <textarea id="ph" value={hdrs} onChange={(e) => setHdrs(e.target.value)} style={{ minHeight: '4rem' }} className="code" placeholder={'HTTP-Referer: https://example.org\nX-Title: Priorscope'} />
        <p className="hint">For optional attribution headers such as OpenRouter’s. Not for secrets: put keys in the key field.</p></details>
      <Err msg={a.error} />
      <div className="row" style={{ marginTop: '.6rem' }}><button className="primary" disabled={a.busy}>{edit ? 'Save changes' : 'Add provider'}</button>{onCancel && <button type="button" onClick={onCancel}>Cancel</button>}</div>
    </form>
  )
}

export default function Models() {
  useTitle('Models')
  const { settings, refreshSettings } = useApp()
  const { data: profiles, reload, loading } = useLoad(() => get('/api/providers'), [])
  const { data: hw } = useLoad(() => get('/api/providers/hardware'), [])
  const [adding, setAdding] = useState(false), [editing, setEditing] = useState<number | null>(null)
  const [results, setResults] = useState<Record<number, any>>({})
  const [rm, setRm] = useState<any>(null)
  const a = useAction()
  const done = (created?: any) => { setAdding(false); setEditing(created?.id ?? null); reload(); refreshSettings() }
  return (
    <>
      <h1>Models</h1>
      <p className="muted">Priorscope uses a language model to split ideas into claims, write search queries and judge papers. Every number and every quote it relies on is checked by code afterwards. Choose one and run the model check to see how well it does the job.</p>
      {hw && (
        <section className="card" aria-labelledby="hw">
          <h2 id="hw" style={{ marginTop: 0 }}>This computer</h2>
          <p>{hw.ram_gb ? `${hw.ram_gb} GB memory` : 'Memory unknown'} · {hw.gpu ? `${hw.gpu} found` : 'no supported GPU found (CPU only)'} · {hw.cpus} CPU cores · {hw.disk_free_gb} GB free disk</p>
          <Note kind={hw.guidance.tier === 'too_small' ? 'warn' : 'info'} title="Suggestion:">{hw.guidance.suggestion}</Note>
        </section>
      )}
      {loading && <Loading />}
      {profiles?.length === 0 && <Note kind="warn" title="No model yet.">Add one below. The simplest free option is Ollama (ollama.com): install it, run <span className="mono">ollama pull qwen2.5:7b</span>, then add “Ollama” here.</Note>}
      {profiles?.map((p: any) => (
        editing === p.id ? <ModelForm key={p.id} initial={p} onDone={done} onCancel={() => setEditing(null)} /> :
        <article key={p.id} className="card" aria-labelledby={`pr${p.id}`}>
          <h2 id={`pr${p.id}`} style={{ marginTop: 0 }}>{p.name} {p.is_default && <Badge kind="info">Used for checks</Badge>} {p.is_local ? <Badge kind="ok">Local</Badge> : <Badge kind="warn">Remote</Badge>}</h2>
          <p className="small muted">{p.adapter} · {p.base_url} · model {p.model || 'not chosen'}{p.embed_model ? ` · embeddings ${p.embed_model}` : ''}{p.has_key ? ` · key ends in ${p.key_hint}` : ''}</p>
          {p.warnings.map((w: string) => <Note key={w} kind="warn">{w}</Note>)}
          <div className="row">
            <button className="primary" disabled={a.busy || !p.model} onClick={() => a.run(async () => { const r = await post(`/api/providers/${p.id}/check`); setResults({ ...results, [p.id]: r }) })}>{a.busy ? 'Checking… this can take a few minutes' : 'Check this model'}</button>
            {!p.is_default && <button onClick={() => a.run(async () => { await post(`/api/providers/${p.id}/default`); done() })}>Use this model</button>}
            <button onClick={() => setEditing(p.id)}>Edit</button>
            <button className="danger" onClick={() => setRm(p)}>Remove</button>
          </div>
          {results[p.id] && <CheckResult r={results[p.id]} />}
        </article>
      ))}
      <Err msg={a.error} />
      {adding ? <ModelForm onDone={(c) => done(c)} onCancel={() => setAdding(false)} /> : <button onClick={() => setAdding(true)}>Add a model provider</button>}
      {profiles && profiles.length > 1 && (
        <section className="card" aria-labelledby="emb"><h2 id="emb" style={{ marginTop: 0 }}>Embeddings</h2>
          <label htmlFor="ep">Which provider supplies embeddings?</label>
          <select id="ep" value={settings?.embed_profile_id ?? ''} onChange={(e) => put('/api/settings/embed-profile', { profile_id: e.target.value ? +e.target.value : null }).then(refreshSettings)}>
            <option value="">The default model’s provider, if it has an embedding model</option>
            {profiles.filter((p: any) => p.embed_model).map((p: any) => <option key={p.id} value={p.id}>{p.name} ({p.embed_model})</option>)}</select></section>
      )}
      <Confirm open={!!rm} title="Remove this provider?" danger confirmLabel="Remove" onCancel={() => setRm(null)} onConfirm={() => a.run(async () => { await del(`/api/providers/${rm.id}`); setRm(null); done() })}>
        <p>“{rm?.name}” and its saved key are deleted from this machine.</p></Confirm>
    </>
  )
}
