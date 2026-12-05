import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { get, post, put, useLoad } from '../api'
import { useApp } from '../App'
import { Badge, Err, Loading, Note, useAction, useTitle } from '../ui'
import { CheckResult, ModelForm } from './Models'

const STEPS = ['This computer', 'Choose a model', 'Test the model', 'Try a sample idea']
const SAMPLE = {
  name: 'Sample project',
  title: 'Sample: thermal cameras for crack detection',
  text: 'Detect hairline cracks in concrete bridge decks by fusing thermal camera images taken at dawn with ordinary RGB images, using a small vision transformer trained on images from one city only.',
}

export default function Welcome() {
  useTitle('Set up')
  const { refreshSettings } = useApp()
  const nav = useNavigate()
  const [step, setStep] = useState(0)
  const { data: hw } = useLoad(() => get('/api/providers/hardware'), [])
  const { data: profiles, reload } = useLoad(() => get('/api/providers'), [])
  const [result, setResult] = useState<any>(null)
  const a = useAction()
  const prof = profiles?.find((p: any) => p.is_default) || profiles?.[0]
  const finish = async (go: boolean) => {
    await put('/api/settings/onboarded', { done: true }); refreshSettings()
    if (!go) { nav('/'); return }
    const p = await post('/api/projects', { name: SAMPLE.name, mode: 'novelty' })
    const i = await post(`/api/projects/${p.id}/ideas`, { title: SAMPLE.title, text: SAMPLE.text })
    nav(`/p/${p.id}/idea/${i.id}`)
  }
  return (
    <>
      <h1>Set up Priorscope</h1>
      <p className="muted">Four short steps. You can leave at any time and come back from the Projects page.</p>
      <ol className="wiz" aria-label="Setup steps">
        {STEPS.map((s, i) => <li key={s} className={i < step ? 'done' : ''} aria-current={i === step ? 'step' : undefined}>{i + 1}. {s}{i < step ? ' (done)' : ''}</li>)}
      </ol>

      {step === 0 && (
        <section className="card" aria-labelledby="s0">
          <h2 id="s0" style={{ marginTop: 0 }}>This computer</h2>
          {!hw ? <Loading /> : (<>
            <p>{hw.ram_gb ? `${hw.ram_gb} GB memory` : 'Memory unknown'} · {hw.gpu ? `${hw.gpu} found` : 'no supported GPU found (CPU only)'} · {hw.cpus} CPU cores · {hw.disk_free_gb} GB free disk</p>
            <Note kind={hw.guidance.tier === 'too_small' ? 'warn' : 'info'} title="Suggestion:">{hw.guidance.suggestion}</Note>
            <p className="hint">Smaller models make more mistakes. Priorscope drops any quote it cannot verify, but a weak model can still miss real overlap.</p>
          </>)}
          <button className="primary" onClick={() => setStep(1)}>Next</button>
        </section>
      )}

      {step === 1 && (
        <section aria-labelledby="s1">
          <h2 id="s1">Choose a model</h2>
          {prof ? (
            <><div className="card"><p><Badge kind="ok">Model added</Badge> {prof.name}: {prof.model || 'no model chosen yet'} ({prof.is_local ? 'runs on this computer' : 'remote: text is sent to the provider'})</p>
              <div className="row"><button className="primary" disabled={!prof.model} onClick={() => setStep(2)}>Next</button>
                <Link to="/models">Edit on the Models page</Link></div>
            </div>
            {!prof.model && <><Note kind="warn" title="Choose a model name.">Press “Load list from provider” to see what is available, pick one, and save.</Note>
              <ModelForm initial={prof} onDone={() => reload()} /></>}</>
          ) : (<>
            <Note title="Easiest free option:">Install Ollama from ollama.com, run <span className="mono">ollama pull qwen2.5:7b</span> (or <span className="mono">qwen2.5:3b</span> on small computers), then add it below. Prefer an API or a gateway such as OmniRoute or FreeLLMAPI? Pick it in the list.</Note>
            <ModelForm onDone={() => reload()} />
          </>)}
          <p><button onClick={() => setStep(0)}>Back</button></p>
        </section>
      )}

      {step === 2 && prof && (
        <section className="card" aria-labelledby="s2">
          <h2 id="s2" style={{ marginTop: 0 }}>Test the model</h2>
          <p>A short battery of tests with known answers, graded by code. It can take a few minutes on a local model.</p>
          <div className="row">
            <button className="primary" disabled={a.busy} onClick={() => a.run(async () => { setResult(await post(`/api/providers/${prof.id}/check`)) })}>{a.busy ? 'Testing… please wait' : 'Run the model check'}</button>
            <button onClick={() => setStep(3)}>{result ? 'Next' : 'Skip the test'}</button>
          </div>
          <Err msg={a.error} />
          {result && <CheckResult r={result} />}
          <p><button onClick={() => setStep(1)}>Back</button></p>
        </section>
      )}

      {step === 3 && (
        <section className="card" aria-labelledby="s3">
          <h2 id="s3" style={{ marginTop: 0 }}>Try a sample idea</h2>
          <p>This creates a small sample project with an invented idea so you can watch a full check, including the evidence and the confidence level, before using your own.</p>
          <blockquote className="quote">{SAMPLE.text}</blockquote>
          <Err msg={a.error} />
          <div className="row">
            <button className="primary" disabled={a.busy} onClick={() => a.run(() => finish(true))}>Create the sample and open it</button>
            <button disabled={a.busy} onClick={() => a.run(() => finish(false))}>Finish without a sample</button>
            <button onClick={() => setStep(2)}>Back</button>
          </div>
        </section>
      )}
    </>
  )
}
