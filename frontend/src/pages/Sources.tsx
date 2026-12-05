import { useState } from 'react'
import { put } from '../api'
import { useApp } from '../App'
import { Badge, Err, Note, useAction, useTitle } from '../ui'

export default function Sources() {
  useTitle('Sources')
  const { settings, refreshSettings } = useApp()
  const [keys, setKeys] = useState<Record<string, string>>({}), [email, setEmail] = useState<string | null>(null)
  const a = useAction()
  if (!settings) return null
  const enabled: string[] = settings.sources.filter((s: any) => s.enabled).map((s: any) => s.name)
  return (
    <>
      <h1>Paper sources</h1>
      <p className="muted">Priorscope searches these free scholarly databases. Each has its own rate limit; Priorscope waits between requests and caches answers for a week. Terms below were read from each provider on {settings.terms_checked}; providers change them, so re-check if something starts failing.</p>
      {settings.offline && <Note kind="ok" title="Offline mode is on.">No source is contacted, whatever is enabled here.</Note>}
      <Err msg={a.error} />
      {settings.sources.map((s: any) => (
        <article key={s.name} className="card" aria-labelledby={`s-${s.name}`}>
          <div className="topline">
            <h2 id={`s-${s.name}`} style={{ margin: 0 }}>{s.name}</h2>
            <label className="inline"><input type="checkbox" checked={s.enabled} onChange={(e) => a.run(async () => { await put('/api/settings/sources', { enabled: e.target.checked ? [...enabled, s.name] : enabled.filter((n) => n !== s.name) }); refreshSettings() })} /> Use this source</label>
          </div>
          <p>{s.summary} <a href={s.terms_url} target="_blank" rel="noreferrer noopener">Read the provider’s page</a></p>
          {s.needs_key && (
            <>
              {!s.has_key && <Note kind="warn" title="A free key is required.">{s.name} is skipped until you add one, so nothing is sent without it.</Note>}
              <label htmlFor={`k-${s.name}`}>API key {s.has_key && <Badge kind="ok">saved</Badge>}</label>
              <div className="row"><input id={`k-${s.name}`} type="password" autoComplete="off" style={{ flex: 1 }} value={keys[s.name] || ''} onChange={(e) => setKeys({ ...keys, [s.name]: e.target.value })} placeholder={s.has_key ? 'Saved. Paste a new key to replace it.' : ''} />
                <button disabled={!keys[s.name] || a.busy} onClick={() => a.run(async () => { await put(`/api/settings/source-key/${s.name}`, { key: keys[s.name] }); setKeys({ ...keys, [s.name]: '' }); refreshSettings() })}>Save key</button>
                {s.has_key && <button onClick={() => a.run(async () => { await put(`/api/settings/source-key/${s.name}`, { key: '' }); refreshSettings() })}>Remove key</button>}</div>
              <p className="hint">Stored encrypted on this machine. Sent only to {s.name}.</p>
            </>
          )}
        </article>
      ))}
      <section className="card" aria-labelledby="em"><h2 id="em" style={{ marginTop: 0 }}>Contact email (optional)</h2>
        <p>Crossref gives faster service to clients that identify themselves. If you enter an email it is sent to Crossref only, as its <span className="mono">mailto</span> parameter, so they can contact you about heavy use. Leave it empty to stay anonymous.</p>
        <label htmlFor="ce">Email</label>
        <div className="row"><input id="ce" type="email" style={{ flex: 1 }} value={email ?? settings.contact_email} onChange={(e) => setEmail(e.target.value)} />
          <button disabled={email === null || a.busy} onClick={() => a.run(async () => { await put('/api/settings/contact-email', { contact_email: email }); setEmail(null); refreshSettings() })}>Save</button></div>
      </section>
    </>
  )
}
