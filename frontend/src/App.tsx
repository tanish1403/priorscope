import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { get, post, put, setCsrf } from './api'
import { Badge, Err, Icon, Loading, Logo, ReticleBg, useAction, useTitle } from './ui'
import { Palette } from './extras'
import Desk from './pages/Desk'
import Finder from './pages/Finder'
import Projects from './pages/Projects'
import Project from './pages/Project'
import Models from './pages/Models'
import Sources from './pages/Sources'
import SettingsPage from './pages/Settings'
import Health from './pages/Health'
import Welcome from './pages/Welcome'

export interface Me { id: number; username: string; is_admin: boolean; csrf: string; theme?: string }
interface Ctx { me: Me; settings: any; refreshSettings: () => void; logout: () => void }
const AppCtx = createContext<Ctx>(null as any)
export const useApp = () => useContext(AppCtx)

function applyTheme(t?: string) {
  const el = document.documentElement
  if (t === 'light' || t === 'dark') el.setAttribute('data-theme', t); else el.removeAttribute('data-theme')
}

function AuthScreen({ needsSetup, signupOpen, onDone }: { needsSetup: boolean; signupOpen: boolean; onDone: (m: Me) => void }) {
  const [u, setU] = useState(''), [p, setP] = useState('')
  const [tab, setTab] = useState<'in' | 'up'>('in')
  const creating = needsSetup || (signupOpen && tab === 'up')
  const a = useAction()
  useTitle(creating ? 'Create your account' : 'Sign in')
  return (
    <div className="authwrap">
      <section className="authart" aria-label="About Priorscope">
        <div className="brand" style={{ margin: 0 }}><Logo /> Priorscope</div>
        <h1>Is your idea already out there?</h1>
        <p>Search the literature, read the closest papers, and see the exact sentences that overlap with yours, each one checked against the source.</p>
        <ReticleBg />
      </section>
      <main id="main" className="authform">
        <form onSubmit={(e) => { e.preventDefault(); a.run(async () => {
          const r = await post(needsSetup ? '/api/auth/setup' : creating ? '/api/auth/signup' : '/api/auth/login', { username: u, password: p })
          setCsrf(r.csrf); onDone(await get('/api/auth/me').then((m) => ({ ...m, csrf: r.csrf })))
        }) }}>
          {signupOpen && !needsSetup && (
            <div className="segmented authtoggle" role="group" aria-label="Sign in or create an account">
              <button type="button" aria-pressed={tab === 'in'} onClick={() => setTab('in')}>Sign in</button>
              <button type="button" aria-pressed={tab === 'up'} onClick={() => setTab('up')}>Create account</button>
            </div>
          )}
          <h2 style={{ marginTop: 0 }}>{creating ? 'Create your account' : 'Sign in'}</h2>
          {needsSetup && <p className="hint">This first account is the administrator. Everything you save stays on this computer.</p>}
          <label htmlFor="u">Username</label>
          <input id="u" type="text" autoComplete="username" value={u} onChange={(e) => setU(e.target.value)} required minLength={3} />
          <label htmlFor="p">Password</label>
          <input id="p" type="password" autoComplete={creating ? 'new-password' : 'current-password'} value={p} onChange={(e) => setP(e.target.value)} required />
          {creating && <p className="hint">At least 10 characters.</p>}
          <Err msg={a.error} />
          <div className="row" style={{ marginTop: '1rem' }}><button className="primary" disabled={a.busy}>{creating ? 'Create account' : 'Sign in'}</button></div>
          {!creating && (
            <details className="nohave">
              <summary>No account, or forgot your password?</summary>
              <p>This computer already has an account, so the first-run sign-up is closed. Accounts are added by the administrator under <strong>Settings, Add a user</strong>.</p>
              <p>Locked out? In a terminal on this computer run <code>priorscope list-users</code> to see the accounts, then <code>priorscope reset-password</code> to set a new password. To let people create their own accounts, start with <code>priorscope serve --open-signup</code>.</p>
            </details>
          )}
        </form>
      </main>
    </div>
  )
}

const THEMES = ['system', 'light', 'dark'] as const
const THEME_NAME: Record<string, string> = { system: 'Match device', light: 'Light', dark: 'Dark' }

/** One button that steps through the three theme choices; the Settings page offers the same choice as radio buttons. */
function ThemeSwitch({ theme, onChange }: { theme: string; onChange: (t: string) => void }) {
  const next = THEMES[(THEMES.indexOf(theme as any) + 1) % THEMES.length]
  return (
    <button type="button" className="themeswitch" onClick={() => onChange(next)} title={`Switch to: ${THEME_NAME[next]}`}>
      <Icon name={theme === 'system' ? 'auto' : theme === 'dark' ? 'moon' : 'sun'} />
      <span>Theme: {THEME_NAME[theme] || THEME_NAME.system}</span>
    </button>
  )
}

const NAV = [
  { to: '/', label: 'Desk', icon: 'desk', end: true }, { to: '/projects', label: 'Projects', icon: 'projects' },
  { to: '/finder', label: 'Find papers', icon: 'finder' },
  { to: '/models', label: 'Models', icon: 'models' }, { to: '/sources', label: 'Sources', icon: 'sources' },
  { to: '/settings', label: 'Settings', icon: 'settings' }, { to: '/health', label: 'Health', icon: 'health' },
]

function Shell({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const [settings, setSettings] = useState<any>(null)
  const refreshSettings = useCallback(() => { get('/api/settings').then(setSettings).catch(() => {}) }, [])
  useEffect(() => { refreshSettings() }, [refreshSettings])
  useEffect(() => { applyTheme(settings?.theme) }, [settings?.theme])
  const mode = settings?.privacy_mode
  const chooseTheme = (t: string) => {
    applyTheme(t); setSettings((s: any) => ({ ...s, theme: t }))
    put('/api/settings/theme', { theme: t }).then(refreshSettings).catch(refreshSettings)
  }

  // A new page starts at the top, and keyboard and screen reader users land in the new content, not on the link they left.
  const { pathname } = useLocation()
  const mainRef = useRef<HTMLElement>(null), first = useRef(true)
  useEffect(() => {
    if (first.current) { first.current = false; return }
    window.scrollTo(0, 0); mainRef.current?.focus({ preventScroll: true })
  }, [pathname])

  // Ctrl K (Cmd K) opens search and commands from anywhere.
  const [pal, setPal] = useState(false)
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); setPal((v) => !v) } }
    window.addEventListener('keydown', h)
    return () => window.removeEventListener('keydown', h)
  }, [])

  return (
    <AppCtx.Provider value={{ me, settings, refreshSettings, logout: onLogout }}>
      <a className="skip" href="#main">Skip to content</a>
      <div className="shell">
        <header className="rail">
          <Link to="/" className="brand"><Logo /> Priorscope</Link>
          <button type="button" className="searchbtn" onClick={() => setPal(true)} aria-label="Search and commands (Control K)">
            <Icon name="search" /><span>Search</span><kbd className="kbdhint">Ctrl K</kbd></button>
          <nav className="navlist" aria-label="Main">
            {NAV.map((n) => <NavLink key={n.to} className="nav" to={n.to} end={n.end}><Icon name={n.icon} /><span>{n.label}</span></NavLink>)}
          </nav>
          <div className="spacer" />
          <div className="who">
            {mode && (
              <p className="mode">
                {mode === 'offline' && <Badge kind="ok">Offline: nothing leaves this computer</Badge>}
                {mode === 'local_model_online_search' && <Badge kind="info">Local model, online search</Badge>}
                {mode === 'remote_model' && <Badge kind="warn">Remote model: text is sent out</Badge>}
              </p>
            )}
            {settings && <ThemeSwitch theme={settings.theme || 'system'} onChange={chooseTheme} />}
            <p className="account">Signed in as <strong>{me.username}</strong></p>
            <button className="signout" onClick={onLogout}>Sign out</button>
          </div>
        </header>
        <main id="main" className="main" tabIndex={-1} ref={mainRef}>
          <Routes>
            <Route path="/" element={<Desk />} />
            <Route path="/projects" element={<Projects />} />
            <Route path="/finder" element={<Finder />} />
            <Route path="/p/:pid/*" element={<Project />} />
            <Route path="/models" element={<Models />} />
            <Route path="/sources" element={<Sources />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="/health" element={<Health />} />
            <Route path="/welcome" element={<Welcome />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </main>
      </div>
      <Palette open={pal} onClose={() => setPal(false)} refreshSettings={refreshSettings} />
    </AppCtx.Provider>
  )
}

export default function App() {
  const [state, setState] = useState<'loading' | 'setup' | 'login' | 'in'>('loading')
  const [signupOpen, setSignupOpen] = useState(false)
  const [me, setMe] = useState<Me | null>(null)
  const nav = useNavigate()
  const boot = useCallback(async () => {
    try {
      const m = await get('/api/auth/me'); setCsrf(m.csrf); setMe(m); setState('in')
    } catch {
      try { const st = await get('/api/auth/status'); setSignupOpen(!!st.signup_open); setState(st.needs_setup ? 'setup' : 'login') } catch { setState('login') }
    }
  }, [])
  useEffect(() => { boot() }, [boot])
  useEffect(() => {
    const h = () => { setMe(null); setState('login') }
    window.addEventListener('priorscope:unauth', h)
    return () => window.removeEventListener('priorscope:unauth', h)
  }, [])
  if (state === 'loading') return <main id="main" style={{ padding: '3rem' }}><Loading /></main>
  if (state === 'setup' || state === 'login')
    return <AuthScreen needsSetup={state === 'setup'} signupOpen={signupOpen} onDone={(m) => { setMe(m); setState('in'); nav('/') }} />
  return <Shell me={me!} onLogout={async () => { try { await post('/api/auth/logout') } catch {} setMe(null); setState('login'); nav('/') }} />
}
export { put }
