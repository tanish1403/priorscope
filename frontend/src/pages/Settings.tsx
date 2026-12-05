import { useState } from 'react'
import { fmtDate, get, post, put, del, setCsrf, useLoad } from '../api'
import { useApp } from '../App'
import { Badge, Confirm, Err, Loading, Note, useAction, useTitle } from '../ui'

const MODES: [string, string, string][] = [
  ['offline', 'Offline', 'offline'],
  ['local_model_online_search', 'Local model, online search', 'local_model_online_search'],
  ['remote_model', 'Remote model', 'remote_model'],
]

export default function SettingsPage() {
  useTitle('Settings')
  const { me, settings, refreshSettings, logout } = useApp()
  const { data: sb } = useLoad(() => get('/api/sandbox'), [])
  const { data: audit } = useLoad(() => get('/api/audit'), [])
  const [cur, setCur] = useState(''), [nw, setNw] = useState(''), [pwOk, setPwOk] = useState(false)
  const [nu, setNu] = useState(''), [np, setNp] = useState(''), [na, setNa] = useState(false), [made, setMade] = useState('')
  const [confirm, setConfirm] = useState(false), [typed, setTyped] = useState('')
  const a = useAction(), b = useAction(), c = useAction(), d = useAction()
  const [theme, setTheme] = useState<string | null>(null)   // optimistic: respond at once, save in the background
  if (!settings) return <Loading />
  const shownTheme = theme ?? settings.theme
  const chooseTheme = (t: string) => {
    setTheme(t)
    if (t === 'light' || t === 'dark') document.documentElement.setAttribute('data-theme', t); else document.documentElement.removeAttribute('data-theme')
    put('/api/settings/theme', { theme: t }).then(refreshSettings).catch(() => setTheme(null))
  }
  return (
    <>
      <h1>Settings</h1>

      <section className="card" aria-labelledby="th"><h2 id="th" style={{ marginTop: 0 }}>Appearance</h2>
        <fieldset style={{ border: 0, padding: 0 }}><legend className="sr">Theme</legend>
          {['system', 'light', 'dark'].map((t) => <label key={t} className="inline" style={{ marginRight: '1rem' }}><input type="radio" name="theme" checked={shownTheme === t} onChange={() => chooseTheme(t)} /> {t === 'system' ? 'Match my device' : t[0].toUpperCase() + t.slice(1)}</label>)}
        </fieldset></section>

      <section className="card" aria-labelledby="pv"><h2 id="pv" style={{ marginTop: 0 }}>Privacy: what leaves this machine</h2>
        {MODES.map(([k, title, key]) => (
          <div key={k} className="card flat" style={settings.privacy_mode === k ? { borderColor: 'var(--accent)', borderWidth: 2 } : {}}>
            <strong>{title}</strong> {settings.privacy_mode === k && <Badge kind="info">Current mode</Badge>}
            <p style={{ margin: '.2rem 0 0' }}>{settings.privacy[key]}</p>
          </div>
        ))}
        <p className="hint">The mode is worked out from your settings: offline switch first, then whether your chosen model runs on this computer.</p>
        <label className="inline"><input type="checkbox" disabled={!me.is_admin} checked={settings.offline} onChange={(e) => a.run(async () => { await put('/api/settings/offline', { offline: e.target.checked }); refreshSettings() })} /> Offline mode {!me.is_admin && <span className="muted">(administrators only)</span>}</label>
        <Err msg={a.error} />
      </section>

      <section className="card" aria-labelledby="sbx"><h2 id="sbx" style={{ marginTop: 0 }}>Experiment sandbox</h2>
        {!sb ? <Loading /> : <>
          <p>{sb.available ? <Badge kind={sb.network_blocked ? 'ok' : 'warn'}>{sb.network_blocked ? 'Ready, network blocked by the OS' : 'Ready, network NOT blocked'}</Badge> : <Badge kind="warn">Not available</Badge>} {sb.reason}</p>
          {sb.advice.map((x: string) => <p key={x} className="hint">{x}</p>)}
          {sb.packages_installed.length > 0 && <p className="small muted">Packages: {sb.packages_installed.join(', ')}</p>}
          {sb.available && sb.packages_installed.length === 0 && <p className="hint">Only the Python standard library is installed. Run <span className="mono">priorscope sandbox-install</span> to add numpy, pandas, scikit-learn and matplotlib.</p>}
          <p className="hint">Notebooks can still be generated and downloaded without the sandbox; they just contain no results.</p></>}
      </section>

      <section className="card" aria-labelledby="pw"><h2 id="pw" style={{ marginTop: 0 }}>Password</h2>
        <form onSubmit={(e) => { e.preventDefault(); b.run(async () => { const r = await post('/api/auth/password', { current: cur, new: nw }); setCsrf(r.csrf); setCur(''); setNw(''); setPwOk(true) }) }}>
          <label htmlFor="cp">Current password</label><input id="cp" type="password" autoComplete="current-password" value={cur} onChange={(e) => setCur(e.target.value)} required />
          <label htmlFor="np">New password (at least 10 characters)</label><input id="np" type="password" autoComplete="new-password" value={nw} onChange={(e) => setNw(e.target.value)} required minLength={10} />
          <Err msg={b.error} />{pwOk && <Note kind="ok">Password changed. Other devices were signed out.</Note>}
          <button className="primary" style={{ marginTop: '.6rem' }} disabled={b.busy}>Change password</button>
        </form></section>

      {me.is_admin && settings.multi_user !== undefined && (
        <section className="card" aria-labelledby="au"><h2 id="au" style={{ marginTop: 0 }}>Add a user</h2>
          <form onSubmit={(e) => { e.preventDefault(); c.run(async () => { await post('/api/auth/users', { username: nu, password: np, is_admin: na }); setMade(nu); setNu(''); setNp('') }) }}>
            <label htmlFor="nu">Username</label><input id="nu" type="text" value={nu} onChange={(e) => setNu(e.target.value)} required minLength={3} />
            <label htmlFor="npw">Temporary password</label><input id="npw" type="password" autoComplete="new-password" value={np} onChange={(e) => setNp(e.target.value)} required minLength={10} />
            <label className="inline" style={{ marginTop: '.5rem' }}><input type="checkbox" checked={na} onChange={(e) => setNa(e.target.checked)} /> Administrator</label>
            <Err msg={c.error} />{made && <Note kind="ok">User “{made}” created. Each user’s projects are private to them.</Note>}
            <div style={{ marginTop: '.6rem' }}><button className="primary" disabled={c.busy}>Create user</button></div>
          </form></section>
      )}

      <section className="card" aria-labelledby="ad"><h2 id="ad" style={{ marginTop: 0 }}>Recent activity on your account</h2>
        {!audit ? <Loading /> : <table><thead><tr><th>When</th><th>What</th><th>Detail</th></tr></thead><tbody>{audit.slice(0, 15).map((r: any, i: number) => <tr key={i}><td>{fmtDate(r.at)}</td><td>{r.action.replace(/_/g, ' ')}</td><td>{r.detail}</td></tr>)}</tbody></table>}
      </section>

      <section className="card" aria-labelledby="dl" style={{ borderColor: 'var(--bad)' }}><h2 id="dl" style={{ marginTop: 0 }}>Delete my data</h2>
        <p>Deletes your account and everything in it: projects, ideas, reports, notebooks, notes, saved model settings and keys, and your activity log. Export projects first if you may want them. Papers in the shared cache contain no personal data and stay.</p>
        <button className="danger" onClick={() => setConfirm(true)}>Delete my account and data</button><Err msg={d.error} />
      </section>
      <Confirm open={confirm} title="Delete everything?" danger confirmLabel="Delete permanently" disabled={typed !== 'delete'} onCancel={() => { setConfirm(false); setTyped('') }}
        onConfirm={() => d.run(async () => { await del('/api/me/data'); logout() })}>
        <p>This cannot be undone. Type <strong>delete</strong> to confirm.</p>
        <label htmlFor="dc" className="sr">Type delete to confirm</label><input id="dc" type="text" value={typed} onChange={(e) => setTyped(e.target.value)} autoComplete="off" />
      </Confirm>
    </>
  )
}
