import { get, useLoad } from '../api'
import { Badge, Err, Loading, useTitle } from '../ui'

export default function Health() {
  useTitle('Health')
  const { data, error, loading, reload } = useLoad(() => get('/api/doctor'), [])
  return (
    <>
      <h1>Health check</h1>
      <p className="muted">Checks this installation and says how to fix anything that is wrong. The same checks run from the command line with <span className="mono">priorscope doctor</span>.</p>
      <button onClick={reload}>Run again</button>
      {loading && <Loading what="Checking" />}<Err msg={error} />
      {data && (
        <>
          <p style={{ marginTop: '1rem' }}>{data.ok ? <Badge kind="ok">Everything required is working</Badge> : <Badge kind="bad">Something needs attention</Badge>}</p>
          <table><thead><tr><th>Check</th><th>Status</th><th>Details</th></tr></thead><tbody>
            {data.checks.map((c: any) => <tr key={c.name}><td>{c.name}</td><td><Badge kind={c.ok ? 'ok' : 'bad'}>{c.ok ? 'OK' : 'Fix needed'}</Badge></td><td>{c.detail}{c.fix && <><br /><strong>How to fix:</strong> {c.fix}</>}</td></tr>)}
          </tbody></table>
        </>
      )}
    </>
  )
}
