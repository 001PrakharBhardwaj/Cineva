import { useEffect, useRef, useState } from 'react'
import { api, type Caption, type Clip, type Plan, type Project, type SavedPlan } from './api'

const time = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`
const text = (c: Caption) => c.words.map((w) => w.text).join(' ')
const middle = (c: Caption) => (c.words[0].start + c.words[c.words.length - 1].end) / 2

/** Put new words on an old caption, sharing its time out when the word count changes. */
function reword(c: Caption, value: string): Caption {
  const next = value.trim().split(/\s+/)
  if (next.length === c.words.length) return { ...c, words: c.words.map((w, i) => ({ ...w, text: next[i] })) }
  const start = c.words[0].start
  const step = (c.words[c.words.length - 1].end - start) / next.length
  return { ...c, words: next.map((t, i) => ({ text: t, start: start + i * step, end: start + (i + 1) * step })) }
}

type Props = { project: Project; refresh: () => Promise<void>; close: () => void }

export function Editor({ project, refresh, close }: Props) {
  const [saved, setSaved] = useState<SavedPlan>()
  const [plan, setPlan] = useState<Plan>()
  const [original, setOriginal] = useState(false)
  const [error, setError] = useState('')
  const video = useRef<HTMLVideoElement>(null)
  const seek = useRef<number>(undefined)
  const { id, status, rendered } = project

  useEffect(() => {
    if (status === 'working') return
    let live = true
    api.plan(id).then(
      (s) => { if (live) { setSaved(s); setPlan(s.plan) } },
      (e) => { if (live && status === 'ready') setError(e.message) },
    )
    return () => { live = false }
  }, [id, status, rendered])

  async function act(work: () => Promise<unknown>) {
    setError('')
    try {
      await work()
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function playFrom(t: number) {
    seek.current = t
    if (original && video.current) {
      video.current.currentTime = t
      video.current.play()
    } else setOriginal(true)
  }

  function remove() {
    if (confirm(`Delete “${project.name}”? This removes the editor's copy and the finished video. Your own file is not touched.`))
      act(async () => { await api.remove(id); close() })
  }

  const header = (
    <header>
      <h2>{project.name}</h2>
      {status === 'ready' && <a className="button primary" href={`/api/projects/${id}/result.video?download=true`}>Download</a>}
      {status !== 'working' && <button onClick={remove}>Delete</button>}
    </header>
  )

  if (status === 'working')
    return (
      <>
        {header}
        <div className="working" role="status">
          <strong>{project.stage}</strong>
          <progress value={project.progress} aria-label="Progress" />
          <span>You can leave this page open and carry on with something else.</span>
        </div>
      </>
    )

  const changed = saved && plan && plan !== saved.plan
  const setClip = (c: Clip, enabled: boolean) =>
    setPlan({ ...plan!, clips: plan!.clips.map((x) => (x.id === c.id ? { ...x, enabled } : x)) })
  const setCaption = (c: Caption, next: Caption) =>
    setPlan({ ...plan!, captions: plan!.captions.map((x) => (x.id === c.id ? next : x)) })
  const kept = plan?.clips.filter((c) => c.enabled).reduce((n, c) => n + c.end - c.start, 0) ?? 0

  return (
    <>
      {header}
      {status === 'failed' && (
        <p className="error" role="alert">
          {project.error} <button onClick={() => act(() => api.retry(id))}>Try again</button>
        </p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {plan && saved && (
        <div className="editor">
          <section className="preview">
            <div className="toggle">
              <button aria-pressed={!original} onClick={() => setOriginal(false)}>Edited</button>
              <button aria-pressed={original} onClick={() => { seek.current = undefined; setOriginal(true) }}>Original</button>
            </div>
            <video
              ref={video} controls key={original ? 'original' : `v${rendered}`}
              src={`/api/projects/${id}/${original ? 'source' : 'result'}.video?v=${rendered}`}
              onLoadedMetadata={(e) => {
                if (original && seek.current !== undefined) {
                  e.currentTarget.currentTime = seek.current
                  e.currentTarget.play()
                }
              }}
            />
            <p>{time(project.media!.duration)} of footage, {time(kept)} after editing</p>
            {plan.notes.map((n) => <p key={n} className="note">{n}</p>)}
            {saved.history.length > 1 && (
              <label>Version
                <select
                  value={saved.number}
                  onChange={(e) => {
                    const n = Number(e.target.value)
                    act(async () => { const old = await api.plan(id, n); await api.savePlan(id, old.plan) })
                  }}
                >
                  {saved.history.map((h) => (
                    <option key={h.number} value={h.number}>
                      {h.number === saved.number ? `Version ${h.number} (now)` : `Go back to version ${h.number}`}
                    </option>
                  ))}
                </select>
              </label>
            )}
          </section>
          <section className="parts" aria-label="Parts of the video">
            <div className="bar">
              <label className="check">
                <input type="checkbox" checked={plan.show_captions} onChange={(e) => setPlan({ ...plan, show_captions: e.target.checked })} />
                Show captions
              </label>
              <span />
              {changed && <button onClick={() => setPlan(saved.plan)}>Discard changes</button>}
              <button className="primary" disabled={!changed} onClick={() => act(() => api.savePlan(id, plan))}>Update video</button>
            </div>
            <p className="hint">Untick a part to cut it. Tick a cut part to bring it back. Click a caption to fix its words.</p>
            <ol>
              {plan.clips.map((c) => {
                const captions = plan.captions.filter((x) => middle(x) >= c.start && middle(x) < c.end)
                const what = c.kind === 'silence' ? 'Pause' : c.kind === 'filler' ? 'Filler word' : 'No speech'
                return (
                  <li key={c.id} className={c.enabled ? '' : 'cut'}>
                    <input type="checkbox" checked={c.enabled} aria-label={`Keep ${time(c.start)} to ${time(c.end)}`} onChange={(e) => setClip(c, e.target.checked)} />
                    <button className="time" title="Play this part of the original" onClick={() => playFrom(c.start)}>{time(c.start)}</button>
                    <div>
                      {captions.length === 0 && <em>{what}, {(c.end - c.start).toFixed(1)}s</em>}
                      {captions.map((x) => (
                        <input
                          key={x.id + text(x)} className="caption" defaultValue={text(x)} aria-label="Caption" maxLength={200}
                          size={Math.max(6, text(x).length)} disabled={!c.enabled}
                          onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                          onBlur={(e) => {
                            if (!e.target.value.trim()) e.target.value = text(x)
                            else if (e.target.value.trim() !== text(x)) setCaption(x, reword(x, e.target.value))
                          }}
                        />
                      ))}
                    </div>
                  </li>
                )
              })}
            </ol>
          </section>
        </div>
      )}
    </>
  )
}
