import { Fragment, useEffect, useRef, useState } from 'react'
import {
  api, CAPTION_STYLES, LETTERING, LOOKS, TRANSITIONS, seconds, size, type CaptionStyle, type Title, type TitleStyle, type Caption, type Clip, type ExportFile, type Look, type Plan, type Project, type Quality, type SavedPlan,
  type Shape, type TransitionStyle,
} from './api'

const time = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`
const text = (c: Caption) => c.words.map((w) => w.text).join(' ')
const middle = (c: Caption) => (c.words[0].start + c.words[c.words.length - 1].end) / 2
const UNDER_MUSIC = 0.25
const CHANGES = {
  talking: ['Cut the intro', 'Make it 30 seconds', 'Cut the part where I say …', 'Make the captions bigger', 'Warmer colours', 'Undo'],
  montage: ['Shorten the intro', 'Replace the last shot', 'Move shot 3 to the start', 'Make it 20 seconds', 'Music quieter', 'Undo'],
}
const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)

/** Put new words on an old caption, sharing its time out when the word count changes. */
function reword(c: Caption, value: string): Caption {
  const next = value.trim().split(/\s+/)
  if (next.length === c.words.length) return { ...c, words: c.words.map((w, i) => ({ ...w, text: next[i] })) }
  const start = c.words[0].start
  const step = (c.words[c.words.length - 1].end - start) / next.length
  return { ...c, words: next.map((t, i) => ({ text: t, start: start + i * step, end: start + (i + 1) * step })) }
}

/** The first shot fades in and the last fades out, whatever order the shots are in now. */
function refade(clips: Clip[]): Clip[] {
  const on = clips.filter((c) => c.enabled)
  return clips.map((c) => ({ ...c, fade_in: c === on[0], fade_out: c === on[on.length - 1] }))
}

const SHAPES: [Shape, string][] = [['same', 'Same shape'], ['9:16', 'Vertical 9:16'], ['16:9', 'Wide 16:9'], ['1:1', 'Square 1:1']]
const QUALITIES: [Quality, string][] = [['standard', 'Standard'], ['best', 'Best quality (bigger file)'], ['small', 'Small file for sharing (720p)']]
const shapeName = (s: Shape) => SHAPES.find(([v]) => v === s)![1]
const qualityName = (q: Quality) => ({ standard: 'standard', best: 'best quality', small: 'small file' })[q]

/** Other shapes and qualities of the finished video. They are made beside it and kept until the next change. */
function Exports({ project, act, editable }: { project: Project; act: (w: () => Promise<unknown>) => void; editable: boolean }) {
  const [files, setFiles] = useState<ExportFile[]>([])
  const [shape, setShape] = useState<Shape>('same')
  const [quality, setQuality] = useState<Quality>('small')
  const { id, status, rendered } = project
  useEffect(() => {
    if (status !== 'working') api.exports(id).then(setFiles, () => setFiles([]))
  }, [id, status, rendered])
  if (!editable && !files.length) return null
  const same = shape === 'same' && quality === 'standard'
  return (
    <div className="exports">
      <strong>Export</strong>
      {editable && (
        <div className="row">
          <select aria-label="Shape" value={shape} onChange={(e) => setShape(e.target.value as Shape)}>
            {SHAPES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
          <select aria-label="Quality" value={quality} onChange={(e) => setQuality(e.target.value as Quality)}>
            {QUALITIES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
          <button disabled={same} title={same ? 'That is the video above: use Download' : ''}
            onClick={() => act(() => api.exportVideo(id, shape, quality))}>Make it</button>
        </div>
      )}
      {files.length > 0 && (
        <ul>
          {files.map((f) => (
            <li key={f.file}>
              <a href={`/api/projects/${id}/exports/${f.file}`}>{shapeName(f.shape)}, {qualityName(f.quality)}</a>
              <small> {size(f.bytes)}</small>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

type Props = { project: Project; refresh: () => Promise<void>; close: () => void }
type Original = { file: string; t: number }

/** Where each clip that is in the video starts and ends in the finished video, as the renderer counts it. */
function spans(plan: Plan) {
  let at = 0
  return plan.clips.filter((c) => c.enabled).map((c) => {
    const length = Math.max(1, Math.round(seconds(c) * plan.fps)) / plan.fps
    const span = { id: c.id, start: at, end: at + length }
    at += length
    return span
  })
}

/** Titles and text on the picture. Text sits on the shot shown when it was added, and moves with it. */
function Titles({ plan, setPlan, now }: { plan: Plan; setPlan: (p: Plan) => void; now: () => number }) {
  const parts = spans(plan)
  const total = parts.length ? parts[parts.length - 1].end : 0
  const fresh = () => { let n = 1; while (plan.titles.some((t) => t.id === `x${n}`)) n++; return `x${n}` }
  const put = (titles: Title[]) => setPlan({ ...plan, titles })
  const edit = (t: Title, change: Partial<Title>) => put(plan.titles.map((x) => (x.id === t.id ? { ...x, ...change } : x)))
  const main = (kind: 'opening' | 'ending') => plan.titles.find((t) => t.kind === kind)
  function setMain(kind: 'opening' | 'ending', text: string) {
    const old = main(kind)
    if (old) put(text ? plan.titles.map((x) => (x === old ? { ...x, text } : x)) : plan.titles.filter((x) => x !== old))
    else if (text) put([...plan.titles, { id: fresh(), kind, text, sub: null, clip: null, offset: 0,
      seconds: Math.round(Math.min(kind === 'opening' ? 3 : 3.5, Math.max(1, total / 3)) * 10) / 10, position: 'middle' }])
  }
  function addText() {
    const at = Math.min(Math.max(0, now()), total - 0.01)
    const span = parts.find((x) => x.start <= at && at < x.end) ?? parts[parts.length - 1]
    if (!span) return
    const position = plan.show_captions && plan.captions.length ? (plan.caption_position === 'bottom' ? 'top' : 'bottom') : 'middle'
    put([...plan.titles, { id: fresh(), kind: 'text', text: 'Your text', sub: null, clip: span.id,
      offset: Math.round((at - span.start) * 100) / 100, seconds: 2.5, position }])
  }
  const when = (t: Title) => { const x = parts.find((p) => p.id === t.clip); return x ? x.start + t.offset : null }
  const opening = main('opening'), ending = main('ending')
  const texts = plan.titles.filter((t) => t.kind === 'text').sort((a, b) => (when(a) ?? 1e9) - (when(b) ?? 1e9))
  return (
    <details className="titles-panel" open={plan.titles.length > 0}>
      <summary>Titles and text{plan.titles.length ? ` (${plan.titles.length})` : ''}</summary>
      <div className="fields">
        <label>Opening title
          <input maxLength={80} value={opening?.text ?? ''} placeholder="None" onChange={(e) => setMain('opening', e.target.value)} />
        </label>
        <label>Line under it
          <input maxLength={80} value={opening?.sub ?? ''} placeholder="None" disabled={!opening}
            onChange={(e) => opening && edit(opening, { sub: e.target.value || null })} />
        </label>
        <label>Closing words
          <input maxLength={80} value={ending?.text ?? ''} placeholder="None" onChange={(e) => setMain('ending', e.target.value)} />
        </label>
        <label>Lettering
          <select value={plan.title_style} onChange={(e) => setPlan({ ...plan, title_style: e.target.value as TitleStyle })}>
            {LETTERING.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
      </div>
      {texts.length > 0 && (
        <ul className="texts">
          {texts.map((t) => {
            const at = when(t)
            return (
              <li key={t.id} className={at == null ? 'cut' : ''}>
                <span className="time">{at == null ? 'hidden' : time(at)}</span>
                <input maxLength={80} value={t.text} aria-label="Text" onChange={(e) => edit(t, { text: e.target.value })} />
                <select aria-label="Where on the picture" value={t.position} onChange={(e) => edit(t, { position: e.target.value as Title['position'] })}>
                  <option value="top">Top</option><option value="middle">Middle</option><option value="bottom">Bottom</option>
                </select>
                <select aria-label="How long" value={t.seconds} onChange={(e) => edit(t, { seconds: Number(e.target.value) })}>
                  {[1.5, 2.5, 4, 6].map((n) => <option key={n} value={n}>{n} s</option>)}
                </select>
                <button aria-label={`Remove “${t.text}”`} onClick={() => put(plan.titles.filter((x) => x !== t))}>✕</button>
              </li>
            )
          })}
        </ul>
      )}
      <p className="hint">
        <button onClick={addText}>Add text here</button> adds text where the edited video is paused. Text stays with its shot when shots
        move, and is hidden while that shot is cut.
      </p>
    </details>
  )
}

/** Titles left empty are dropped rather than refused. */
const tidy = (p: Plan): Plan => ({ ...p, titles: p.titles.filter((t) => t.text.trim()).map((t) => ({ ...t, text: t.text.trim() })) })

export function Editor({ project, refresh, close }: Props) {
  const [saved, setSaved] = useState<SavedPlan>()
  const [plan, setPlan] = useState<Plan>()
  const [original, setOriginal] = useState<Original | null>(null)
  const [song, setSong] = useState<Plan['music']>(null)
  const [error, setError] = useState('')
  const [ask, setAsk] = useState('')
  const askBox = useRef<HTMLInputElement>(null)
  const video = useRef<HTMLVideoElement>(null)
  const { id, status, rendered } = project
  const montage = project.options?.mode ? project.options.mode === 'montage' : !!project.files
  const several = !!project.files  // a montage, or talking videos joined together
  const hasMusic = !!project.files?.some((f) => f.kind === 'music')
  const names = Object.fromEntries((project.files ?? []).map((f) => [f.file, f.name]))

  useEffect(() => {
    if (status === 'working') return
    let live = true
    api.plan(id).then(
      (s) => {
        if (!live) return
        setSaved(s)
        setPlan(s.plan)
        if (s.plan.music) setSong(s.plan.music)
        // Music switched off and saved: the first version still knows the song.
        else if (hasMusic) api.plan(id, 1).then((f) => live && setSong(f.plan.music), () => {})
      },
      (e) => { if (live && status === 'ready') setError(e.message) },
    )
    return () => { live = false }
  }, [id, status, rendered, hasMusic])

  async function act(work: () => Promise<unknown>) {
    setError('')
    try {
      await work()
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function playFrom(file: string, t: number) {
    if (original?.file === file && video.current) {
      video.current.currentTime = t
      video.current.play()
    } else setOriginal({ file, t })
  }

  function remove() {
    if (confirm(`Delete “${project.name}”? This removes the editor's copies and the finished video. Your own files are not touched.`))
      act(async () => { await api.remove(id); close() })
  }

  function rename() {
    const name = prompt('A new name for this video:', project.name)
    if (name && name.trim() && name.trim() !== project.name) act(() => api.rename(id, name.trim()))
  }

  function forget() {
    if (confirm('Delete the editor\'s copies of your original files? The finished video and its exports stay, but the video ' +
      'can\'t be changed any more. Your own files elsewhere are not touched.'))
      act(() => api.deleteOriginals(id))
  }

  const deleted = !!project.originals_deleted
  const header = (
    <header>
      <h2>{project.name}</h2>
      <button className="quiet" onClick={rename}>Rename</button>
      <span className="grow" />
      {status === 'ready' && <a className="button primary" href={`/api/projects/${id}/result.video?download=true`}>Download</a>}
      {status === 'ready' && !deleted && <button onClick={forget}>Delete originals</button>}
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
          <button disabled={project.stage === 'Stopping'} onClick={() => act(() => api.stop(id))}>
            {project.stage === 'Stopping' ? 'Stopping…' : 'Stop'}
          </button>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
      </>
    )

  if (deleted)
    return (
      <>
        {header}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="editor">
          <section className="preview">
            <video controls key={`v${rendered}`} src={`/api/projects/${id}/result.video?v=${rendered}`} />
            <p className="note">Your original files were deleted from the editor, so this video can't be changed any more.
              The finished video and its exports are kept until you delete the project.</p>
            <Exports project={project} act={act} editable={false} />
          </section>
        </div>
      </>
    )

  const changed = saved && plan && plan !== saved.plan
  const setClips = (clips: Clip[]) => setPlan({ ...plan!, clips: montage ? refade(clips) : clips })
  const setClip = (c: Clip, enabled: boolean) => setClips(plan!.clips.map((x) => (x.id === c.id ? { ...x, enabled } : x)))
  const move = (i: number, by: number) => {
    const next = [...plan!.clips]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    setClips(next)
  }
  const setCaption = (c: Caption, next: Caption) =>
    setPlan({ ...plan!, captions: plan!.captions.map((x) => (x.id === c.id ? next : x)) })
  const kept = plan?.clips.filter((c) => c.enabled).reduce((n, c) => n + seconds(c), 0) ?? 0
  const sourceUrl = (file: string) =>
    several ? `/api/projects/${id}/files/${encodeURIComponent(file)}` : `/api/projects/${id}/source.video`
  const isPhoto = (c: Clip) => project.files?.find((f) => f.file === c.source)?.kind === 'photo'

  function music(on: boolean) {
    if (!montage) return setPlan({ ...plan!, music: on ? song! : null })  // the voice stays as it is
    const level = on ? UNDER_MUSIC : 1
    setPlan({ ...plan!, music: on ? song! : null, clips: plan!.clips.map((c) => (isPhoto(c) ? c : { ...c, volume: level })) })
  }
  /** Speed changes keep a shot's length in the video, so the beat holds: the editor works out the footage. */
  function speedOf(i: number, how: string) {
    const what = { slow: `slow motion on shot ${i + 1}`, ramp: `speed ramp on shot ${i + 1}`, normal: `normal speed for shot ${i + 1}` }[how]
    if (what) act(() => api.revise(id, what))
  }
  const speedName = (c: Clip) => (c.speed_to ? 'ramp' : c.speed < 1 ? 'slow' : 'normal')
  const talkSpeed = plan?.clips[0]?.speed ?? 1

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
              <button aria-pressed={!original} onClick={() => setOriginal(null)}>Edited</button>
              <button aria-pressed={!!original} onClick={() => setOriginal({ file: original?.file ?? project.source, t: 0 })}>
                {several ? 'Your file' : 'Original'}
              </button>
            </div>
            {original && several && <p className="which">{names[original.file]}</p>}
            {original && several && /\.jpg$/.test(original.file) ? (
              <img className="still" src={sourceUrl(original.file)} alt={names[original.file]} />
            ) : (
              <video
                ref={video} controls key={original ? 'o' + original.file : `v${rendered}`}
                src={original ? sourceUrl(original.file) : `/api/projects/${id}/result.video?v=${rendered}`}
                onLoadedMetadata={(e) => {
                  if (original?.t) {
                    e.currentTarget.currentTime = original.t
                    e.currentTarget.play()
                  }
                }}
              />
            )}
            <p>
              {project.footage != null && `${time(project.footage)} of ${montage ? 'video' : 'footage'}, `}
              {time(kept)} after editing
            </p>
            <form
              className="change"
              onSubmit={(e) => {
                e.preventDefault()
                const text = ask.trim()
                if (text) act(async () => { await api.revise(id, text); setAsk('') })
              }}
            >
              <label htmlFor="change"><strong>Ask for a change</strong></label>
              <div className="row">
                <input
                  id="change" ref={askBox} value={ask} maxLength={600} disabled={!!changed} autoComplete="off"
                  placeholder={montage ? 'For example: replace the last shot' : 'For example: cut the intro'}
                  onChange={(e) => setAsk(e.target.value)}
                />
                <button className="primary" disabled={!ask.trim() || !!changed}>Change</button>
              </div>
              {changed ? (
                <small>Update the video or discard your changes first.</small>
              ) : (
                <span className="examples">
                  {CHANGES[montage ? 'montage' : 'talking'].map((x) => (
                    <button
                      key={x} type="button"
                      onClick={() => {
                        setAsk(x.replace(' …', ' '))
                        if (x.endsWith('…')) setTimeout(() => askBox.current?.focus())
                      }}
                    >{x}</button>
                  ))}
                </span>
              )}
              {project.reply && (project.reply.version === null || project.reply.version === saved.number) && (
                <div className="reply" role="status">
                  <p className="asked">“{project.reply.request}”</p>
                  {project.reply.stopped && <p className="missed">Stopped. Nothing was changed.</p>}
                  {project.reply.done.length > 0 && (
                    <ul>{project.reply.done.map((d) => <li key={d}>✓ {sentence(d)}</li>)}</ul>
                  )}
                  {project.reply.not_done.length > 0 && (
                    <p className="missed">
                      {project.reply.done.length ? 'Not done: ' : 'Nothing was changed. Not possible: '}
                      {project.reply.not_done.join('; ')}.
                    </p>
                  )}
                </div>
              )}
            </form>
            {plan.notes.filter((n) => !n.startsWith('Changed: ')).map((n) => <p key={n} className="note">{n}</p>)}
            {saved.history.length > 1 && (
              <label>Version
                <select
                  value={saved.number}
                  onChange={(e) => {
                    const n = Number(e.target.value)
                    act(async () => { const old = await api.plan(id, n); await api.savePlan(id, old.plan, n) })
                  }}
                >
                  {saved.history.map((h) => {
                    const what = h.label ? `: ${h.label.length > 60 ? h.label.slice(0, 58) + '…' : h.label}` : ''
                    return (
                      <option key={h.number} value={h.number}>
                        {h.number === saved.number ? `Version ${h.number} (now)${what}` : `Go back to version ${h.number}${what}`}
                      </option>
                    )
                  })}
                </select>
              </label>
            )}
            {status === 'ready' && <Exports project={project} act={act} editable />}
          </section>
          <section className="parts" aria-label="Parts of the video">
            <div className="bar">
              {montage ? (
                song && (
                  <label className="check">
                    <input type="checkbox" checked={!!plan.music} onChange={(e) => music(e.target.checked)} />
                    Music: {names[song.source]}
                  </label>
                )
              ) : (
                <>
                  <label className="check">
                    <input type="checkbox" checked={plan.show_captions} onChange={(e) => setPlan({ ...plan, show_captions: e.target.checked })} />
                    Show captions
                  </label>
                  {song && (
                    <label className="check">
                      <input type="checkbox" checked={!!plan.music} onChange={(e) => music(e.target.checked)} />
                      Music: {names[song.source]}
                    </label>
                  )}
                  <label className="inline">Speed
                    <select value={talkSpeed} onChange={(e) => setPlan({ ...plan, clips: plan.clips.map((c) => ({ ...c, speed: Number(e.target.value), speed_to: null })) })}>
                      {[1, 1.1, 1.25, 1.5, 2].includes(talkSpeed) ? null : <option value={talkSpeed}>{talkSpeed}×</option>}
                      <option value={1}>Normal</option><option value={1.1}>1.1×</option><option value={1.25}>1.25×</option>
                      <option value={1.5}>1.5×</option><option value={2}>2×</option>
                    </select>
                  </label>
                  <label className="check">
                    <input type="checkbox" checked={plan.clean_sound} onChange={(e) => setPlan({ ...plan, clean_sound: e.target.checked })} />
                    Take out background noise
                  </label>
                </>
              )}
              <label className="inline">Look
                <select value={plan.look} onChange={(e) => setPlan({ ...plan, look: e.target.value as Look })}>
                  {LOOKS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
                </select>
              </label>
              <label className="inline">Transitions
                <select value={plan.transitions === 'auto' ? 'none' : plan.transitions}
                  onChange={(e) => setPlan({ ...plan, transitions: e.target.value as TransitionStyle })}>
                  {TRANSITIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
                </select>
              </label>
              {montage && plan.music && (
                <label className="check">
                  <input type="checkbox" checked={plan.beat_zooms} onChange={(e) => setPlan({ ...plan, beat_zooms: e.target.checked })} />
                  Zooms on the beat
                </label>
              )}
              {montage && (
                <label className="check">
                  <input type="checkbox" checked={plan.sound_effects} onChange={(e) => setPlan({ ...plan, sound_effects: e.target.checked })} />
                  Whooshes
                </label>
              )}
              {!montage && plan.show_captions && (
                <>
                  <label className="inline">Captions
                    <select value={plan.caption_size} onChange={(e) => setPlan({ ...plan, caption_size: e.target.value as Plan['caption_size'] })}>
                      <option value="small">Small</option><option value="medium">Medium</option><option value="large">Large</option>
                    </select>
                  </label>
                  <select aria-label="Caption position" value={plan.caption_position} onChange={(e) => setPlan({ ...plan, caption_position: e.target.value as Plan['caption_position'] })}>
                    <option value="bottom">Bottom</option><option value="middle">Middle</option><option value="top">Top</option>
                  </select>
                  <select aria-label="Caption style" value={plan.caption_style} onChange={(e) => setPlan({ ...plan, caption_style: e.target.value as CaptionStyle })}>
                    {CAPTION_STYLES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
                  </select>
                </>
              )}
              <span />
              {changed && <button onClick={() => setPlan(saved.plan)}>Discard changes</button>}
              <button className="primary" disabled={!changed} onClick={() => act(() => api.savePlan(id, tidy(plan)))}>Update video</button>
            </div>
            <Titles plan={plan} setPlan={setPlan} now={() => (!original && video.current ? video.current.currentTime : 0)} />
            {montage ? (
              <>
                <p className="hint">
                  These are the shots, in order. Untick one to cut it, use the arrows to move it, ask for a change by its number (“replace shot 3”), or click its picture to
                  watch that part of your file.{song && ' Every shot lasts a whole number of beats, so cuts stay on the beat after changes, and transitions move with the shots.'}
                </p>
                <ol className="shots">
                  {plan.clips.map((c, i) => (
                    <li key={c.id} className={c.enabled ? '' : 'cut'}>
                      <span className="num" aria-hidden>{i + 1}</span>
                      <input type="checkbox" checked={c.enabled} aria-label={`Keep shot ${i + 1}`} onChange={(e) => setClip(c, e.target.checked)} />
                      <button className="shot" title="Watch this part of your file" onClick={() => playFrom(c.source, c.start)}>
                        <img src={`/api/projects/${id}/thumb/${encodeURIComponent(c.source)}?t=${((c.start + c.end) / 2).toFixed(1)}`} alt="" loading="lazy" />
                      </button>
                      <div className="about">
                        <span className="name">{names[c.source] ?? c.source}</span>
                        <small>
                          {isPhoto(c) ? `Photo, ${seconds(c).toFixed(1)}s` : `${time(c.start)} to ${time(c.end)}, ${seconds(c).toFixed(1)}s`}
                          {c.hold > 0 && `, last frame held ${c.hold}s`}
                        </small>
                        {!isPhoto(c) && (
                          <span className="shot-tools">
                            <select aria-label={`Speed of shot ${i + 1}`} value={speedName(c)} disabled={!!changed || !c.enabled}
                              title={changed ? 'Update the video first' : 'The shot keeps its length, so the cuts stay on the beat'}
                              onChange={(e) => speedOf(i, e.target.value)}>
                              <option value="normal">Normal speed</option>
                              <option value="slow">Slow motion</option>
                              <option value="ramp">Speed ramp</option>
                            </select>
                            <label className="check">
                              <input type="checkbox" checked={c.steady} onChange={(e) => setClips(plan.clips.map((x) => (x.id === c.id ? { ...x, steady: e.target.checked } : x)))} />
                              Steady
                            </label>
                          </span>
                        )}
                      </div>
                      <button aria-label={`Move shot ${i + 1} earlier`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
                      <button aria-label={`Move shot ${i + 1} later`} disabled={i === plan.clips.length - 1} onClick={() => move(i, 1)}>↓</button>
                    </li>
                  ))}
                </ol>
              </>
            ) : (
              <>
                <p className="hint">Untick a part to cut it. Tick a cut part to bring it back. Click a caption to fix its words.</p>
                <ol>
                  {plan.clips.map((c, i) => {
                    const head = several && (i === 0 || plan.clips[i - 1].source !== c.source)
                    const captions = plan.captions.filter((x) => x.source === c.source && middle(x) >= c.start && middle(x) < c.end)
                    const what = c.kind === 'silence' ? 'Pause' : c.kind === 'filler' ? 'Filler word' : 'No speech'
                    return (
                      <Fragment key={c.id}>
                      {head && <li className="file-head">{names[c.source] ?? c.source}</li>}
                      <li className={c.enabled ? '' : 'cut'}>
                        <input type="checkbox" checked={c.enabled} aria-label={`Keep ${time(c.start)} to ${time(c.end)}`} onChange={(e) => setClip(c, e.target.checked)} />
                        <button className="time" title="Play this part of the original" onClick={() => playFrom(c.source, c.start)}>{time(c.start)}</button>
                        <div>
                          {captions.length === 0 && <em>{what}, {seconds(c).toFixed(1)}s</em>}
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
                      </Fragment>
                    )
                  })}
                </ol>
              </>
            )}
          </section>
        </div>
      )}
    </>
  )
}
