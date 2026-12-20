import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, type Project, type System } from './api'
import { Editor } from './Editor'
import { NewVideo } from './NewVideo'
import './style.css'

function App() {
  const [projects, setProjects] = useState<Project[]>([])
  const [system, setSystem] = useState<System>()
  const [open, setOpen] = useState<string>()
  const [error, setError] = useState('')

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
  return (
    <div className="app">
      <nav aria-label="Your videos">
        <h1>AI video editor</h1>
        <button className={project ? '' : 'primary'} onClick={() => setOpen(undefined)}>New video</button>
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
      </nav>
      <main>
        {error && <p className="error" role="alert">{error}</p>}
        {system && !system.speech_ready && (
          <p className="error" role="alert">The speech model is missing. Close the editor and run setup.bat.</p>
        )}
        {project ? (
          <Editor key={project.id} project={project} refresh={refresh} close={() => setOpen(undefined)} />
        ) : (
          <NewVideo created={async (p) => { await refresh(); setOpen(p.id) }} />
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
