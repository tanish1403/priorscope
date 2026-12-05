import { useId, useRef, useState } from 'react'
import { api, post } from './api'
import { Err, KIND_LABEL, useAction } from './ui'

/** What the server read from the files (see backend/priorscope/ingest.py). */
export interface Material {
  files: { name: string; kind: string; chars: number; tables: number; has_idea: boolean; has_data: boolean; concepts: string[]; warnings: string[] }[]
  errors: { name: string; message: string }[]
  idea_text: string
  data_text: string
  title: string
  concepts: string[]
  metrics: { name: string; value: number; raw: string; unit: string }[]
}
export interface Applied { title: string; text: string; claims: { kind: string; text: string }[]; results: string }

export const ACCEPT = '.pdf,.docx,.pptx,.xlsx,.xlsm,.csv,.tsv,.py,.ipynb,.md,.markdown,.txt,.tex,.rst'
const KIND_NAME: Record<string, string> = { pdf: 'PDF', docx: 'Word', pptx: 'Slides', sheet: 'Sheet', text: 'Text', python: 'Python', notebook: 'Notebook' }

function FileGlyph({ kind }: { kind: string }) {
  const k = kind === 'python' || kind === 'notebook' ? 'code' : kind === 'sheet' ? 'sheet' : kind === 'pptx' ? 'slides' : 'doc'
  return (
    <svg className={`fglyph ${k}`} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 2.8h8l4.2 4.2V20a1.2 1.2 0 01-1.2 1.2H6A1.2 1.2 0 014.8 20V4A1.2 1.2 0 016 2.8z" /><path d="M14 2.8V7h4.2" />
      {k === 'code' && <path d="M10 12l-2 2 2 2M14 12l2 2-2 2" />}
      {k === 'sheet' && <path d="M8 11h8M8 14.5h8M8 18h8M12 11v7" />}
      {k === 'slides' && <><rect x="8" y="11" width="8" height="5" rx=".6" /><path d="M12 16v2.5" /></>}
      {k === 'doc' && <path d="M8 12h8M8 15h8M8 18h5" />}
    </svg>
  )
}

/** Drop files here, or browse. Reads them on the server (nothing is stored) and hands back the result. */
export function Dropzone({ onRead, compact, label = 'Add files', hint }: {
  onRead: (m: Material) => void; compact?: boolean; label?: string; hint?: string
}) {
  const [over, setOver] = useState(false)
  const [names, setNames] = useState<string[]>([])
  const input = useRef<HTMLInputElement>(null)
  const a = useAction()
  const id = useId()
  const send = (list: FileList | null) => {
    if (!list || list.length === 0) return
    const fd = new FormData()
    const files = Array.from(list).slice(0, 8)
    files.forEach((f) => fd.append('files', f))
    setNames(files.map((f) => f.name))
    a.run(async () => { onRead(await api<Material>('POST', '/api/ingest', fd)) })
  }
  return (
    <div className={`dropzone${over ? ' over' : ''}${compact ? ' compact' : ''}${a.busy ? ' busy' : ''}`}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); send(e.dataTransfer.files) }}>
      <input ref={input} id={id} type="file" multiple accept={ACCEPT} className="sr"
        onChange={(e) => { send(e.target.files); e.target.value = '' }} aria-describedby={`${id}-h`} />
      <svg className="dz-icon" viewBox="0 0 48 48" fill="none" aria-hidden="true">
        <rect x="7" y="9" width="24" height="31" rx="3" stroke="currentColor" strokeWidth="2" opacity=".45" />
        <rect x="15" y="5" width="24" height="31" rx="3" fill="var(--surface)" stroke="currentColor" strokeWidth="2" />
        <path d="M27 27V15m0 0l-4.5 4.5M27 15l4.5 4.5" stroke="url(#dzg)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
        <defs><linearGradient id="dzg" x1="0" y1="0" x2="1" y2="1"><stop stopColor="#5b2ee6" /><stop offset="1" stopColor="#f0436a" /></linearGradient></defs>
      </svg>
      <div className="dz-text">
        <label htmlFor={id} className="dz-btn">{a.busy ? 'Reading…' : label}</label>
        <span className="dz-or"> or drop them here</span>
        <p className="hint" id={`${id}-h`}>{hint || 'Papers and drafts (PDF, Word), slides (PowerPoint), data (Excel, CSV), code (.py, .ipynb), Markdown or LaTeX. Up to 8 files, 15 MB each. Files are read on this computer and not stored.'}</p>
        {a.busy && <ul className="dz-names" aria-live="polite">{names.map((n) => <li key={n}><span className="spinner" aria-hidden="true" />{n}</li>)}</ul>}
      </div>
      <Err msg={a.error} />
    </div>
  )
}

/** Shows what was read: editable idea text and results data, the techniques seen in code, numbers found.
 *  "Draft with the model" turns the material into a short idea statement and starting claims. */
export function MaterialReview({ m, onApply, onDiscard, applyLabel = 'Use this', want = 'both' }: {
  m: Material; onApply: (a: Applied) => void; onDiscard: () => void; applyLabel?: string; want?: 'both' | 'idea' | 'data'
}) {
  const [title, setTitle] = useState(m.title)
  const [text, setText] = useState(m.idea_text)
  const [data, setData] = useState(m.data_text)
  const [claims, setClaims] = useState<{ kind: string; text: string }[]>([])
  const [useIdea, setUseIdea] = useState(want !== 'data' && !!m.idea_text)
  const [useData, setUseData] = useState(want !== 'idea' && !!m.data_text)
  const [by, setBy] = useState('')
  const [tab, setTab] = useState<'idea' | 'data'>(want === 'data' || (!m.idea_text && m.data_text) ? 'data' : 'idea')
  const d = useAction()
  const tid = useId()
  return (
    <section className="material" aria-label="What was read from your files">
      <header className="mat-head">
        <ul className="mat-files">
          {m.files.map((f) => (
            <li key={f.name} title={f.warnings.join(' ')}>
              <FileGlyph kind={f.kind} /><span className="fn">{f.name}</span>
              <span className="fk">{KIND_NAME[f.kind] || f.kind}{f.tables ? `, ${f.tables} table${f.tables === 1 ? '' : 's'}` : ''}</span>
            </li>))}
          {m.errors.map((e) => <li key={e.name} className="bad" title={e.message}><FileGlyph kind="doc" /><span className="fn">{e.name}</span><span className="fk">not read</span></li>)}
        </ul>
        {m.errors.length > 0 && <ul className="mat-errors">{m.errors.map((e) => <li key={e.name}>{e.message}</li>)}</ul>}
      </header>

      {m.concepts.length > 0 && (
        <p className="concepts"><span className="small muted">Techniques seen in the code:</span>{' '}
          {m.concepts.map((c) => <span key={c} className="chip">{c}</span>)}</p>)}

      {want !== 'data' && (
        <><label htmlFor={`${tid}-t`}>Title</label>
          <input id={`${tid}-t`} type="text" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} /></>)}

      <div className="seg-tabs" role="tablist" aria-label="Read from your files">
        {want !== 'data' && <button role="tab" type="button" aria-selected={tab === 'idea'} onClick={() => setTab('idea')}>Idea <span className="count">{text.length.toLocaleString()} chars</span></button>}
        {want !== 'idea' && <button role="tab" type="button" aria-selected={tab === 'data'} onClick={() => setTab('data')}>Results data <span className="count">{m.metrics.length} numbers</span></button>}
      </div>
      {tab === 'idea' && want !== 'data' && (
        <div role="tabpanel" className="mat-panel">
          <label className="inline"><input type="checkbox" checked={useIdea} onChange={(e) => setUseIdea(e.target.checked)} /> Use as the idea text</label>
          <label htmlFor={`${tid}-i`} className="sr">Idea text</label>
          <textarea id={`${tid}-i`} value={text} onChange={(e) => setText(e.target.value)} maxLength={20000} style={{ minHeight: '12rem' }} />
          <div className="row">
            <button type="button" disabled={d.busy || text.trim().length < 20} onClick={() => d.run(async () => {
              const r = await post('/api/ingest/draft', { text, concepts: m.concepts })
              if (r.text) setText(r.text)
              if (r.title) setTitle(r.title)
              setClaims(r.claims); setBy(r.by); setUseIdea(true)
            })}>{d.busy ? 'Drafting…' : 'Draft a short idea with the model'}</button>
            <span className="hint">Turns long material into problem, method, setting and what is new, plus starting claims. You can edit everything.</span>
          </div>
          <Err msg={d.error} />
          {claims.length > 0 && (
            <div className="drafted" aria-live="polite">
              <p className="small muted">{by === 'model' ? 'Drafted by your model.' : 'The model was not available, so these were picked from the text by code.'} They become the idea’s first claims.</p>
              <ul className="claimlist">{claims.map((c, i) => <li key={i}><span className={`kind k-${c.kind}`}>{KIND_LABEL[c.kind]}</span>{c.text}
                <button type="button" className="small quiet" aria-label={`Remove claim ${i + 1}`} onClick={() => setClaims(claims.filter((_, j) => j !== i))}>Remove</button></li>)}</ul>
            </div>)}
        </div>)}
      {tab === 'data' && want !== 'idea' && (
        <div role="tabpanel" className="mat-panel">
          <label className="inline"><input type="checkbox" checked={useData} onChange={(e) => setUseData(e.target.checked)} /> Add to Your results</label>
          <label htmlFor={`${tid}-d`} className="sr">Results data</label>
          <textarea id={`${tid}-d`} className="code" value={data} onChange={(e) => setData(e.target.value)} maxLength={20000} style={{ minHeight: '10rem' }}
            placeholder="No results were found in these files. Paste or type them here." />
          {m.metrics.length > 0 && (
            <details className="metricpeek"><summary>{m.metrics.length} numbers recognised</summary>
              <div className="chips">{m.metrics.slice(0, 24).map((x, i) => <span key={i} className="chip mono">{x.name} <b>{x.raw}</b></span>)}</div>
            </details>)}
        </div>)}

      <div className="row mat-actions">
        <button type="button" className="primary" disabled={(!useIdea || text.trim().length < 10) && (!useData || data.trim().length < 5)}
          onClick={() => onApply({ title: title.trim(), text: useIdea ? text.trim() : '', claims: useIdea ? claims : [], results: useData ? data.trim() : '' })}>{applyLabel}</button>
        <button type="button" onClick={onDiscard}>Discard</button>
      </div>
    </section>
  )
}
