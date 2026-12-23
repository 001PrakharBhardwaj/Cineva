import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, type Project, type System } from './api'
import { Editor } from './Editor'
import { NewVideo } from './NewVideo'
import { Settings } from './Settings'
import './style.css'

function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [system, setSystem] = useState<System>()
  const [open, setOpen] = useState<string>()  // a project's id, "settings", or nothing for a new video
  const [error, setError] = useState('')
  const [closed, setClosed] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setProjects(await api.projects())
      setError('')
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => {
    refresh()
    api.system().then(setSystem, () => {})
  }, [refresh])

  const busy = projects.some((p) => p.status === 'working')
  useEffect(() => {
    if (!busy) return
    const t = setInterval(refresh, 1000)
    return () => clearInterval(t)
  }, [busy, refresh])

  const project = projects.find((p) => p.id === open)

  async function closeEditor() {
    const note = busy ? ' A video is still being made: closing stops it.' : ''
    if (!confirm('Close the editor?' + note + ' To use it again, run start.bat.')) return
    try {
      await api.shutdown()
      setClosed(true)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  if (closed)
    return (
      <div className="closed">
        <h1>Cineva is closed</h1>
        <p>You can close this tab. To use the editor again, run start.bat.</p>
      </div>
    )

  return (
    <div className="app">
      <nav aria-label="Your videos">
        <h1>Cineva</h1>
        <button className={project || open === 'settings' ? '' : 'primary'} onClick={() => setOpen(undefined)}>New video</button>
        <ul>
          {projects.map((p) => (
            <li key={p.id}>
              <button className="project" aria-current={p.id === open} onClick={() => setOpen(p.id)}>
                <span className="name">{p.name}</span>
                <small>{{ working: `${Math.round(p.progress * 100)}%`, ready: 'Ready', failed: 'Failed' }[p.status]}</small>
              </button>
            </li>
          ))}
        </ul>
        {system && (
          <p className="system">
            {system.model_ready ? `Local AI: ${system.model}` : 'Local AI model not installed. Edits use built-in rules.'}
            <br />{system.free_disk_gb} GB free
          </p>
        )}
        <div className="foot">
          <button className="quiet" aria-current={open === 'settings'} onClick={() => setOpen('settings')}>Storage and privacy</button>
          <button className="quiet" onClick={closeEditor}>Close the editor</button>
        </div>
      </nav>
      <main>
        {error && <p className="error" role="alert">{error}</p>}
        {system && !system.speech_ready && (
          <p className="error" role="alert">The speech model is missing. Close the editor and run setup.bat.</p>
        )}
        {project ? (
          <Editor key={project.id} project={project} refresh={refresh} close={() => setOpen(undefined)} />
        ) : open === 'settings' ? (
          <Settings projects={projects} refresh={refresh} open={setOpen} />
        ) : (
          <NewVideo created={async (p) => { await refresh(); setOpen(p.id) }} />
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
