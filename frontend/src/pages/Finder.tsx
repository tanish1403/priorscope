import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { post } from '../api'
import { copyText, ExportMenu } from '../extras'
import { Badge, Err, Icon, Note, useAction, useTitle } from '../ui'

type Sort = 'score' | 'year' | 'cites'
type Facet = 'all' | 'top' | 'journal' | 'conference' | 'preprint'
const FACETS: [Facet, string][] = [['all', 'All'], ['top', 'Listed venues'], ['journal', 'Journals'], ['conference', 'Conferences'], ['preprint', 'Preprints']]
const bibUrl = (keys: string[], fmt: string) => `/api/bibliography?format=${fmt}&` + keys.map((k) => 'key=' + encodeURIComponent(k)).join('&')

function YearBars({ papers, year, setYear }: { papers: any[]; year: number | null; setYear: (y: number | null) => void }) {
  const counts = new Map<number, number>()
  papers.forEach((p) => p.year && counts.set(p.year, (counts.get(p.year) || 0) + 1))
  if (counts.size < 2) return null
  const ys = [...counts.keys()], lo = Math.min(...ys), hi = Math.max(...ys), max = Math.max(...counts.values())
  const span = Array.from({ length: hi - lo + 1 }, (_, i) => lo + i)
  return (
    <div className="yearbars" role="group" aria-label="Papers per year. Select a year to show only that year.">
      {span.map((y) => {
        const n = counts.get(y) || 0
        return (
          <button key={y} aria-pressed={year === y} disabled={!n} onClick={() => setYear(year === y ? null : y)} title={`${y}: ${n} paper${n === 1 ? '' : 's'}`}>
            <span className="bar" style={{ height: `${Math.max(8, (n / max) * 100)}%` }} /><span className="yl">{span.length <= 14 || y % 2 === 0 ? String(y).slice(2) : ''}</span>
            <span className="sr">{y}, {n} papers</span>
          </button>
        )
      })}
    </div>
  )
}

export default function Finder() {
  useTitle('Find papers')
  const [sp, setSp] = useSearchParams()
  const [topic, setTopic] = useState(sp.get('q') || '')
  const [topOnly, setTopOnly] = useState(false), [pubOnly, setPubOnly] = useState(false)
  const [yearFrom, setYearFrom] = useState(''), [limit, setLimit] = useState(30)
  const [res, setRes] = useState<any>(null)
  const [facet, setFacet] = useState<Facet>('all'), [sort, setSort] = useState<Sort>('score'), [year, setYear] = useState<number | null>(null)
  const [sel, setSel] = useState<Set<string>>(new Set()), [open, setOpen] = useState<string>(''), [note, setNote] = useState('')
  const a = useAction()

  function search(e?: React.FormEvent) {
    e?.preventDefault()
    setSp(topic ? { q: topic } : {}, { replace: true })
    a.run(async () => {
      const r = await post('/api/discover', { topic, top_only: topOnly, published_only: pubOnly, limit, year_from: yearFrom ? +yearFrom : null })
      setRes(r); setSel(new Set(r.papers.filter((p: any) => p.top_venue).map((p: any) => p.key))); setFacet('all'); setYear(null); setOpen('')
    })
  }
  useEffect(() => { if (sp.get('q') && !res) search() }, [])   // arriving from a report or the palette

  const shown = useMemo(() => {
    if (!res) return []
    let r = res.papers.filter((p: any) => (facet === 'all' || (facet === 'top' ? p.top_venue : p.venue_kind === facet)) && (!year || p.year === year))
    if (sort === 'year') r = [...r].sort((x: any, y: any) => (y.year || 0) - (x.year || 0))
    if (sort === 'cites') r = [...r].sort((x: any, y: any) => (y.citations || 0) - (x.citations || 0))
    return r
  }, [res, facet, sort, year])
  const keys = [...sel]
  const toggle = (k: string) => setSel((s) => { const n = new Set(s); n.has(k) ? n.delete(k) : n.add(k); return n })
  const flash = (m: string) => { setNote(m); setTimeout(() => setNote(''), 2500) }

  return (
    <>
      <header className="pagehead"><h1>Find papers</h1>
        <p>Give a topic. Priorscope searches every source you enabled, merges duplicates, shows where each paper was published and ranks them with a formula you can read.</p></header>

      <form className="card finderform" onSubmit={search}>
        <label htmlFor="ft">Topic</label>
        <div className="row" style={{ flexWrap: 'nowrap' }}>
          <input id="ft" value={topic} onChange={(e) => setTopic(e.target.value)} required minLength={3} maxLength={500} placeholder="For example: federated learning for medical imaging" />
          <button className="primary" disabled={a.busy || topic.trim().length < 3}><Icon name="search" /> {a.busy ? 'Searching…' : 'Find papers'}</button>
        </div>
        <div className="row opts">
          <label className="inline"><input type="checkbox" checked={topOnly} onChange={(e) => setTopOnly(e.target.checked)} /> Only listed top venues</label>
          <label className="inline"><input type="checkbox" checked={pubOnly} onChange={(e) => setPubOnly(e.target.checked)} /> Hide preprints</label>
          <label className="inline">Since <input style={{ width: '5.5rem' }} inputMode="numeric" pattern="[0-9]{4}" placeholder="year" value={yearFrom} onChange={(e) => setYearFrom(e.target.value.replace(/\D/g, '').slice(0, 4))} aria-label="Published since year" /></label>
          <label className="inline">Show <select value={limit} onChange={(e) => setLimit(+e.target.value)} aria-label="How many papers"><option>20</option><option>30</option><option>45</option><option>60</option></select> papers</label>
        </div>
        <Err msg={a.error} />
      </form>

      {a.busy && <p className="muted" role="status">Searching your sources. The first search can take 10 to 20 seconds because sources limit how fast we may ask.</p>}

      {res && (
        <>
          <div className="finderhead">
            <p style={{ margin: 0 }}><strong>{res.total_found}</strong> {res.total_found === 1 ? 'paper' : 'papers'} found for “{res.topic}”; showing {res.shown === res.total_found ? 'all' : `the best ${res.shown}`}. <strong>{res.top_venue_count}</strong> {res.top_venue_count === 1 ? 'is' : 'are'} in a listed venue.
              {res.expanded_by_model && <> Your model added {res.queries.length - 1} extra search {res.queries.length === 2 ? 'query' : 'queries'}.</>}</p>
            <p className="hint" style={{ margin: '.3rem 0 0' }}>Ranked by {res.formula}. {res.venue_note}</p>
          </div>
          {Object.entries(res.source_errors || {}).map(([k, e]) => <Note key={k} kind="warn" title={`${k} did not answer:`}>{String(e)}</Note>)}
          {res.papers.length === 0 && <Note kind="info" title="No papers matched.">Try broader words, remove the venue or year filter, or enable more sources.</Note>}

          {res.papers.length > 0 && (
            <>
              <div className="toolbar">
                <div className="facets" role="group" aria-label="Venue type">
                  {FACETS.map(([f, l]) => <button key={f} aria-pressed={facet === f} onClick={() => setFacet(f)}>{l}</button>)}
                </div>
                <label className="inline">Sort <select value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
                  <option value="score">Best match</option><option value="year">Newest</option><option value="cites">Most cited</option></select></label>
              </div>
              <YearBars papers={res.papers} year={year} setYear={setYear} />

              <div className="selbar" role="region" aria-label="Reference export">
                <span><strong>{keys.length}</strong> selected</span>
                <button onClick={() => setSel(new Set(shown.map((p: any) => p.key)))}>Select shown</button>
                <button onClick={() => setSel(new Set())} disabled={!keys.length}>Clear</button>
                <span className="grow" />
                <button disabled={!keys.length} onClick={async () => flash((await copyText(bibUrl(keys, 'bibtex'))) ? 'BibTeX copied.' : 'Could not copy. Use Download instead.')}>Copy BibTeX</button>
                {keys.length ? <a className="btn primary" href={bibUrl(keys, 'bibtex')} download>Download .bib</a> : <button className="primary" disabled>Download .bib</button>}
                {keys.length ? <ExportMenu label="Other formats" items={[{ label: 'RIS (Zotero, EndNote, Mendeley)', href: bibUrl(keys, 'ris') }, { label: 'CSL-JSON (Zotero, Pandoc)', href: bibUrl(keys, 'csl') }, { label: 'Plain reference list', href: bibUrl(keys, 'text') }]} /> : null}
              </div>
              <p role="status" className="small" style={{ minHeight: '1.2em', margin: '.2rem 0' }}>{note}</p>

              <ol className="plist">
                {shown.map((p: any, n: number) => (
                  <li key={p.key} className={`pcard${sel.has(p.key) ? ' picked' : ''}`}>
                    <label className="pick"><input type="checkbox" checked={sel.has(p.key)} onChange={() => toggle(p.key)} /><span className="sr">Select {p.title}</span></label>
                    <div>
                      <h2>{p.url ? <a href={p.url} target="_blank" rel="noreferrer noopener">{p.title}</a> : p.title}</h2>
                      <p className="meta">
                        {p.top_venue ? <Badge kind="ok">★ {p.venue_name}</Badge>
                          : p.venue_kind === 'preprint' ? <Badge kind="">Preprint</Badge>
                          : p.venue ? <Badge kind="">{p.venue.length > 48 ? p.venue.slice(0, 47) + '…' : p.venue}</Badge> : <Badge kind="">Venue unknown</Badge>}
                        <span>{p.year || 'year unknown'}</span>
                        <span>{p.citations != null ? `${p.citations.toLocaleString()} citations` : 'citations unknown'}</span>
                        <span className="muted">{p.authors.slice(0, 3).join(', ')}{p.authors.length > 3 ? ' et al.' : ''}</span>
                      </p>
                      <div className="score"><span className="sr">Match score {Math.round(p.score * 100)} out of 100</span>
                        <i style={{ width: `${Math.round(p.score * 100)}%` }} /><b aria-hidden="true">{Math.round(p.score * 100)}</b></div>
                      {p.abstract && <>
                        <p className={`abs${open === p.key ? ' open' : ''}`}>{p.abstract}</p>
                        <button className="link" aria-expanded={open === p.key} onClick={() => setOpen(open === p.key ? '' : p.key)}>{open === p.key ? 'Show less' : 'Read abstract'}</button>
                      </>}
                      <span className="acts">
                        <button className="link" onClick={async () => flash((await copyText(bibUrl([p.key], 'bibtex'))) ? 'BibTeX for this paper copied.' : 'Could not copy.')}>Copy BibTeX</button>
                        {p.pdf_url && <a href={p.pdf_url} target="_blank" rel="noreferrer noopener">Open PDF</a>}
                        {p.doi && <a href={`https://doi.org/${p.doi}`} target="_blank" rel="noreferrer noopener">DOI</a>}
                      </span>
                    </div>
                    <span className="sr">Result {n + 1} of {shown.length}</span>
                  </li>
                ))}
              </ol>
              {shown.length === 0 && <p className="muted">No paper matches these filters. <button className="link" onClick={() => { setFacet('all'); setYear(null) }}>Clear filters</button></p>}
              <p className="small muted">Want to know if your own idea is already published? <Link to="/">Start a check on the Desk</Link>.</p>
            </>
          )}
        </>
      )}
      {!res && !a.busy && (
        <div className="card empty"><p style={{ margin: 0 }}>Try a topic in your own words. Tick “Only listed top venues” to see papers from recognised journals and conferences first.</p></div>
      )}
    </>
  )
}
