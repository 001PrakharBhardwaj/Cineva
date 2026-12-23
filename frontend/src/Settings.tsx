import { useEffect, useState } from 'react'
import { api, size, type Project, type Settings as Info } from './api'

const KEEP: Record<number, string> = { 0: 'Until I delete them', 7: '7 days', 30: '30 days', 90: '90 days' }

type Props = { projects: Project[]; refresh: () => Promise<void>; open: (id: string) => void }

/** Phase 6: where the editor keeps things, for how long, and deleting them. */
export function Settings({ projects, refresh, open }: Props) {
  const [info, setInfo] = useState<Info>()
  const [error, setError] = useState('')

  async function act(work: () => Promise<Info | void>) {
    setError('')
    try {
      const next = await work()
      await refresh()
      setInfo(next || (await api.settings()))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  useEffect(() => { api.settings().then(setInfo, (e) => setError(e.message)) }, [projects.length])

  function removeAll() {
    if (confirm(`Delete all ${projects.length} projects? This removes the editor's copies of your files and every finished ` +
      'video. Your own files elsewhere are not touched. This cannot be undone.'))
      act(() => api.removeAll())
  }

  return (
    <div className="settings">
      <h2>Storage and privacy</h2>
      <p className="lead">
        Everything stays on this computer: no video is ever uploaded. The editor keeps its own copies of your files so
        it can change a video later. Here you choose how long they stay.
      </p>
      {error && <p className="error" role="alert">{error}</p>}
      {info && (
        <>
          <label>Keep projects
            <select value={info.keep_days} onChange={(e) => act(() => api.saveSettings(Number(e.target.value)))}>
              {info.choices.map((d) => <option key={d} value={d}>{KEEP[d] ?? `${d} days`}</option>)}
            </select>
            <small>Older projects are deleted, with their finished videos, when the editor starts and every hour after.
              Download what you want to keep.</small>
          </label>
          <section>
            <h3>Space used: {size(info.total)}</h3>
            <small className="path">In {info.folder}</small>
            {projects.length > 0 && (
              <ul className="space">
                {projects.map((p) => (
                  <li key={p.id}>
                    <button className="link" onClick={() => open(p.id)}>{p.name}</button>
                    <span>{p.originals_deleted ? 'finished video only' : ''}</span>
                    <span>{size(info.projects[p.id] ?? 0)}</span>
                  </li>
                ))}
              </ul>
            )}
            <small>To free space but keep a finished video, open it and press “Delete originals”.</small>
          </section>
          {projects.length > 0 && <button className="danger" onClick={removeAll}>Delete all projects</button>}
        </>
      )}
    </div>
  )
}
