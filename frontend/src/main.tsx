import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, DEMO, media, type Options, type Project, type System } from './api'
import { Editor } from './Editor'
import { NewVideo } from './NewVideo'
import { Settings } from './Settings'
import { Icon } from './ui'
import './style.css'

const LOGO = import.meta.env.BASE_URL + 'cineva-logo.png'
const MARK = import.meta.env.BASE_URL + 'cineva-mark.png'

const STATUS = (p: Project) => ({ working: `${Math.round(p.progress * 100)}%`, ready: 'Ready', failed: 'Failed' })[p.status]
const thumbOf = (p: Project) => media.thumb(p.id, p.source, 1)
const kindOf = (p: Project) => (p.options?.mode ?? (p.files ? 'montage' : 'talking')) === 'montage' ? 'Montage' : 'Talking video'

/** A small picture of a project, or a plain tile when its files are gone. */
function Cover({ project, className }: { project: Project; className: string }) {
  const [broken, setBroken] = useState(false)
  if (broken || project.originals_deleted)
    return <span className={className + ' blank'}><Icon name={project.files ? 'film' : 'talk'} size={20} /></span>
  return <img className={className} src={thumbOf(project)} alt="" loading="lazy" onError={() => setBroken(true)} />
}

function Home({ projects, open, start }: { projects: Project[]; open: (id: string) => void; start: (m: Options['mode']) => void }) {
  return (
    <div className="home">
      <section className="hero">
        <h2>What are we making today?</h2>
        <p>Give Cineva your footage. It cuts, frames, captions and times everything to the music, on your own computer.</p>
        <div className="starts">
          <button className="start" onClick={() => start('talking')}>
            <span className="start-icon"><Icon name="talk" size={26} /></span>
            <strong>Talking video</strong>
            <small>Someone speaking to camera. Pauses cut, captions added, sound cleaned.</small>
          </button>
          <button className="start" onClick={() => start('montage')}>
            <span className="start-icon"><Icon name="film" size={26} /></span>
            <strong>Montage</strong>
            <small>Clips and photos from a trip or an event, cut to the beat of a song.</small>
          </button>
        </div>
      </section>
      {projects.length > 0 && (
        <section>
          <h3 className="section-title">Your videos</h3>
          <ul className="cards">
            {projects.map((p) => (
              <li key={p.id}>
                <button className="card" onClick={() => open(p.id)}>
                  <span className="card-pic">
                    <Cover project={p} className="card-img" />
                    <span className={'badge ' + p.status}>{STATUS(p)}</span>
                    {p.status === 'working' && <span className="card-progress" style={{ width: `${p.progress * 100}%` }} />}
                  </span>
                  <span className="card-name">{p.name}</span>
                  <small>{kindOf(p)}{p.status === 'working' ? ` · ${p.stage}` : ''}</small>
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  )
}

function App() {
  const [projects, setProjects] = useState<Project[]>()
  const [system, setSystem] = useState<System>()
  const [open, setOpen] = useState<string>()  // a project's id, "new", "settings", or nothing for the home screen
  const [mode, setMode] = useState<Options['mode']>('talking')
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

  const list = projects ?? []
  const busy = list.some((p) => p.status === 'working')
  useEffect(() => {
    if (!busy) return
    const t = setInterval(refresh, 1000)
    return () => clearInterval(t)
  }, [busy, refresh])

  const project = list.find((p) => p.id === open)
  const start = (m: Options['mode']) => { setMode(m); setOpen('new') }

  async function closeEditor() {
    if (DEMO) { location.href = '../index.html'; return }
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
        <img className="logo-full big" src={LOGO} alt="Cineva" />
        <h1>Cineva is closed</h1>
        <p>You can close this tab. To use the editor again, run start.bat.</p>
      </div>
    )

  // With nothing made yet, the first screen is the form itself.
  const screen = project ? 'project' : open === 'settings' ? 'settings' : open === 'new' || (projects && !list.length) ? 'new' : 'home'

  return (
    <div className="app">
      <nav aria-label="Your videos">
        <button className="brand" onClick={() => setOpen(undefined)} title="Cineva home">
          <img className="logo-full" src={LOGO} alt="Cineva" />
          <img className="logo-mark" src={MARK} alt="Cineva" />
        </button>
        <button className="primary new-btn" onClick={() => setOpen('new')} title="New video"><Icon name="plus" /> <span className="label">New video</span></button>
        <button className="nav-item" aria-current={screen === 'home'} onClick={() => setOpen(undefined)} title="Home">
          <Icon name="home" /> <span className="label">Home</span>
        </button>
        {list.length > 0 && <p className="nav-label">Recent</p>}
        <ul className="recent">
          {list.map((p) => (
            <li key={p.id}>
              <button className="nav-project" aria-current={p.id === open} onClick={() => setOpen(p.id)} title={p.name}>
                <Cover project={p} className="mini" />
                <span className="name">{p.name}</span>
                <span className={'dot ' + p.status} title={STATUS(p)}>{p.status === 'working' ? STATUS(p) : ''}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="foot">
          {system && (
            <p className="system">
              <span className={'pill ' + (system.model_ready ? 'on' : '')}>
                <Icon name="cpu" size={14} /> {system.model_ready ? `Local AI: ${system.model}` : 'Built-in rules'}
              </span>
              <span>{system.free_disk_gb} GB free</span>
            </p>
          )}
          <button className="nav-item" aria-current={open === 'settings'} onClick={() => setOpen('settings')} title="Storage and privacy">
            <Icon name="shield" /> <span className="label">Storage and privacy</span>
          </button>
          <button className="nav-item" onClick={closeEditor} title={DEMO ? 'Back to the website' : 'Close the editor'}>
            <Icon name={DEMO ? 'left' : 'power'} /> <span className="label">{DEMO ? 'Back to the website' : 'Close the editor'}</span>
          </button>
        </div>
      </nav>
      <main className={"screen-" + screen}>
        {DEMO && (
          <div className="demo-banner" role="note">
            <Icon name="sparkles" size={16} />
            <span><strong>You're exploring a demo of Cineva.</strong> Click around freely: nothing you pick is uploaded, and no video is
              really made. Install Cineva to edit your own videos.</span>
            <a className="button primary small" href="../index.html#install"><Icon name="download" size={14} /> Get Cineva</a>
          </div>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        {system && !system.speech_ready && (
          <p className="error" role="alert">The speech model is missing. Close the editor and run setup.bat.</p>
        )}
        {screen === 'project' && project ? (
          <Editor key={project.id} project={project} refresh={refresh} close={() => setOpen(undefined)} />
        ) : screen === 'settings' ? (
          <Settings projects={list} refresh={refresh} open={setOpen} />
        ) : screen === 'new' ? (
          <NewVideo key={mode} mode={mode} created={async (p) => { await refresh(); setOpen(p.id) }} />
        ) : (
          <Home projects={list} open={setOpen} start={start} />
        )}
      </main>
    </div>
  )
}

createRoot(document.getElementById('root')!).render(<App />)
