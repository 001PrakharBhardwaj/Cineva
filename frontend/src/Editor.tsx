import { Fragment, useEffect, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import {
  ADJUSTMENTS, api, CAPTION_STYLES, DEMO, FITS, INTENSITIES, media, LETTERING, LOOKS, LYRIC_COLORS, LYRIC_POSITIONS, LYRIC_STYLES,
  NO_ADJUST, SHOT_EFFECTS, TRANSITIONS, seconds, size,
  type Adjust, type Caption, type CaptionStyle, type Clip, type ExportFile, type Fit, type Lyric,
  type Look, type Plan, type Project, type Quality, type SavedPlan, type Shape, type ShotEffect, type Title, type TitleStyle, type TransitionStyle,
} from './api'
import { onScreen, titleTimes } from './onscreen'
import { ColourPicker, FontPicker, TextLayer, TextLook } from './text'
import { clock, Group, Icon, Segmented, Switch } from './ui'

const time = (t: number) => `${Math.floor(t / 60)}:${(t % 60).toFixed(1).padStart(4, '0')}`
const text = (c: Caption) => c.words.map((w) => w.text).join(' ')
const middle = (c: Caption) => (c.words[0].start + c.words[c.words.length - 1].end) / 2
const UNDER_MUSIC = 0.25
const CHANGES = {
  talking: ['Cut the intro', 'Make it 30 seconds', 'Cut the part where I say …', 'Make the captions bigger', 'Play it at 1.25x', 'Undo'],
  montage: ['Shorten the intro', 'Replace the last shot', 'Slow motion on shot 2', 'Make it 20 seconds', 'Music quieter', 'Undo'],
}
const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1)
// How each colour look roughly appears, for the swatches: the real look is made by the renderer.
const LOOK_CSS: Record<Look, string> = {
  none: 'none', warm: 'sepia(.28) saturate(1.15) hue-rotate(-6deg)', cool: 'saturate(.9) hue-rotate(12deg) brightness(1.02)',
  cinematic: 'contrast(1.12) saturate(.82) sepia(.12)', bright: 'brightness(1.12) contrast(1.04) saturate(1.1)',
  moody: 'brightness(.82) contrast(1.18) saturate(.72)', black_and_white: 'grayscale(1) contrast(1.15)', vivid: 'saturate(1.45) contrast(1.06)',
  film: 'sepia(.3) contrast(.92) brightness(1.04) saturate(.85)', vhs: 'saturate(1.4) contrast(.9) blur(.6px) brightness(1.05)',
  teal_orange: 'contrast(1.1) saturate(1.15) hue-rotate(-8deg) sepia(.15)',
  neon: 'contrast(1.15) saturate(1.3) brightness(.9) hue-rotate(-12deg)',
  teal_night: 'contrast(1.18) saturate(.7) brightness(.88) hue-rotate(12deg) sepia(.08)',
}

/** Roughly how adjustments look, as a browser filter: to preview a change before the video is made again. Given the
 *  adjustments the video already has, only the difference is shown. */
function adjustCss(a: Adjust | undefined, was?: Adjust): string {
  const n = { ...NO_ADJUST, ...a }, o = { ...NO_ADJUST, ...was }
  const d = (k: keyof Adjust) => n[k] - o[k]
  const parts = [
    d('exposure') && `brightness(${(1 + d('exposure') * 0.45).toFixed(2)})`,
    (d('contrast') || d('fade')) && `contrast(${(1 + d('contrast') * 0.45 - d('fade') * 0.25).toFixed(2)})`,
    (d('saturation') || d('vibrance')) && `saturate(${Math.max(0, 1 + d('saturation') + d('vibrance') * 0.5).toFixed(2)})`,
    d('warmth') > 0 && `sepia(${(d('warmth') * 0.35).toFixed(2)})`,
    d('warmth') < 0 && `hue-rotate(${(d('warmth') * -14).toFixed(0)}deg)`,
    d('tint') && `hue-rotate(${(d('tint') * -10).toFixed(0)}deg)`,
    (d('shadows') || d('highlights')) && `brightness(${(1 + (d('shadows') + d('highlights')) * 0.08).toFixed(2)})`,
  ].filter(Boolean)
  return parts.join(' ') || 'none'
}

/** The user's own colour and picture adjustments, as sliders. */
function Adjustments({ plan, setPlan }: { plan: Plan; setPlan: (p: Plan) => void }) {
  const a = { ...NO_ADJUST, ...plan.adjust }
  const any = ADJUSTMENTS.some(([k]) => a[k])
  return (
    <Group title="Adjust" icon="sliders" aside={any ? <button className="small" onClick={() => setPlan({ ...plan, adjust: NO_ADJUST })}>Reset</button> : undefined}>
      <div className="adjust">
        {ADJUSTMENTS.map(([k, name, both]) => (
          <label key={k} className="row slider">
            <span className="field-label">{name}</span>
            <input type="range" min={both ? -1 : 0} max={1} step={0.05} value={a[k]} aria-label={name}
              className={both ? 'centred' : ''} onDoubleClick={() => setPlan({ ...plan, adjust: { ...a, [k]: 0 } })}
              onChange={(e) => setPlan({ ...plan, adjust: { ...a, [k]: Number(e.target.value) } })} />
            <output>{a[k] > 0 && both ? '+' : ''}{Math.round(a[k] * 100)}</output>
          </label>
        ))}
      </div>
      <small className="hint">On top of the colour look. Double-click a slider to set it back. The preview is close; the video shows it exactly once updated.</small>
    </Group>
  )
}

/** The song's lines in the video: shown or not, their lettering, colour and place, and each line's words. */
function Lyrics({ plan, setPlan, length }: { plan: Plan; setPlan: (p: Plan) => void; length: number }) {
  const start = plan.music?.start ?? 0
  const inside = plan.lyrics.filter((l) => l.words[l.words.length - 1].end > start && l.words[0].start < start + length)
  const text = (l: Lyric) => l.words.map((w) => w.text).join(' ')
  const change = (l: Lyric, value: string) =>
    setPlan({ ...plan, lyrics: plan.lyrics.map((x) => (x.id === l.id ? reword(l, value) : x)) })
  if (!plan.lyrics.length) {
    return (
      <Group title="Lyrics" icon="music">
        <p className="hint">This video was made without the song’s lyrics. To have them, make a new montage with this song and
          choose Lyric edit (pasting the lyrics gives the best result).</p>
      </Group>
    )
  }
  return (
    <Group title="Lyrics" icon="music">
      <Switch label="Show the lyrics" hint="Word by word as they are sung" checked={plan.show_lyrics}
        onChange={(v) => setPlan({ ...plan, show_lyrics: v })} />
      {plan.show_lyrics && (
        <>
          <span className="field-label">Lettering</span>
          <Segmented label="Lyric lettering" value={plan.lyric_font ? ('' as Plan['lyric_style']) : plan.lyric_style} options={LYRIC_STYLES}
            onChange={(v) => setPlan({ ...plan, lyric_style: v, lyric_font: null })} />
          <span className="field-label">Or a font</span>
          <FontPicker value={plan.lyric_font} onChange={(lyric_font) => setPlan({ ...plan, lyric_font })}
            sample={plan.lyrics[0] ? text(plan.lyrics[0]) : ''} none="The lettering above" label="Lyric font" />
          <span className="field-label">Colour</span>
          <div className="colour-dots" role="radiogroup" aria-label="Lyric colour">
            {LYRIC_COLORS.map(([v, name, css]) => (
              <button key={v} type="button" role="radio" aria-checked={plan.lyric_color === v} title={name} aria-label={name}
                style={{ background: css }} onClick={() => setPlan({ ...plan, lyric_color: v })} />
            ))}
          </div>
          <span className="field-label">Place</span>
          <select aria-label="Where the lyrics go" value={plan.lyric_x != null || plan.lyric_y != null ? 'hand' : plan.lyric_position}
            onChange={(e) => setPlan({ ...plan, lyric_position: e.target.value as Plan['lyric_position'], lyric_x: null, lyric_y: null })}>
            {(plan.lyric_x != null || plan.lyric_y != null) && <option value="hand" disabled>Where you dragged them</option>}
            {LYRIC_POSITIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
          <small className="hint">Or drag the lyrics on the video with “Move text”.</small>
          <span className="field-label">They appear</span>
          <Segmented label="How lyrics appear" value={plan.lyric_reveal} options={[['word', 'Word by word'], ['line', 'A line at a time']]}
            onChange={(v) => setPlan({ ...plan, lyric_reveal: v })} />
          <span className="field-label">Lines in this video</span>
          <ol className="lyric-lines">
            {inside.map((l) => (
              <li key={l.id + text(l)}>
                <span className="muted">{clock(Math.max(0, l.words[0].start - start))}</span>
                <input className="caption" defaultValue={text(l)} aria-label="Lyric line" maxLength={200}
                  onKeyDown={(e) => e.key === 'Enter' && e.currentTarget.blur()}
                  onBlur={(e) => {
                    if (!e.target.value.trim()) e.target.value = text(l)
                    else if (e.target.value.trim() !== text(l)) change(l, e.target.value)
                  }} />
              </li>
            ))}
          </ol>
          {!inside.length && <p className="hint">No line of the song is sung in this part of it.</p>}
        </>
      )}
    </Group>
  )
}

/** Put new words on an old caption, sharing its time out when the word count changes. */
function reword<T extends { words: Caption['words'] }>(c: T, value: string): T {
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
    <Group title="Other versions" icon="layers">
      {editable && (
        <div className="row">
          <select aria-label="Shape" value={shape} onChange={(e) => setShape(e.target.value as Shape)}>
            {SHAPES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
          <select aria-label="Quality" value={quality} onChange={(e) => setQuality(e.target.value as Quality)}>
            {QUALITIES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
          <button disabled={same} title={same ? 'That is the video itself: use Download' : ''}
            onClick={() => act(() => api.exportVideo(id, shape, quality))}>Make it</button>
        </div>
      )}
      {files.length > 0 && (
        <ul className="files">
          {files.map((f) => (
            <li key={f.file}>
              <a href={media.exported(id, f.file)}><Icon name="download" size={15} /> {shapeName(f.shape)}, {qualityName(f.quality)}</a>
              <small>{size(f.bytes)}</small>
            </li>
          ))}
        </ul>
      )}
    </Group>
  )
}

type Props = { project: Project; refresh: () => Promise<void>; close: () => void }
type Original = { file: string; t: number }
type Span = { id: string; start: number; end: number; clip: Clip }

/** Where each clip that is in the video starts and ends in the finished video, as the renderer counts it. */
function spans(plan: Plan): Span[] {
  let at = 0
  return plan.clips.filter((c) => c.enabled).map((c) => {
    const length = Math.max(1, Math.round(seconds(c) * plan.fps)) / plan.fps
    const span = { id: c.id, start: at, end: at + length, clip: c }
    at += length
    return span
  })
}

/** Titles and text on the picture. Text sits on the shot shown when it was added, and moves with it. */
function Titles({ plan, setPlan, now, place }: {
  plan: Plan; setPlan: (p: Plan) => void; now: () => number; place: (at: number) => void
}) {
  const parts = spans(plan)
  const total = parts.length ? parts[parts.length - 1].end : 0
  const [open, setOpen] = useState<string | null>(null)
  const fresh = () => { let n = 1; while (plan.titles.some((t) => t.id === `x${n}`)) n++; return `x${n}` }
  const put = (titles: Title[]) => setPlan({ ...plan, titles })
  const edit = (t: Title, change: Partial<Title>) => put(plan.titles.map((x) => (x.id === t.id ? { ...x, ...change } : x)))
  const main = (kind: 'opening' | 'ending') => plan.titles.find((t) => t.kind === kind)
  const times = Object.fromEntries(titleTimes(plan, parts).map(([t, s]) => [t.id, s]))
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
    const id = fresh()
    put([...plan.titles, { id, kind: 'text', text: 'Your text', sub: null, clip: span.id,
      offset: Math.round((at - span.start) * 100) / 100, seconds: 2.5, position }])
    setOpen(id)
  }
  const when = (t: Title) => { const x = parts.find((p) => p.id === t.clip); return x ? x.start + t.offset : null }
  const opening = main('opening'), ending = main('ending')
  const texts = plan.titles.filter((t) => t.kind === 'text').sort((a, b) => (when(a) ?? 1e9) - (when(b) ?? 1e9))
  /** The buttons beside a title: its look, and placing it on the video at a moment it shows. */
  const tools = (t: Title) => (
    <span className="title-tools">
      <button type="button" className={'icon-btn' + (open === t.id ? ' on' : '')} aria-expanded={open === t.id} title="Font, colour, size, animation"
        aria-label={`Style of “${t.text}”`} onClick={() => setOpen(open === t.id ? null : t.id)}><Icon name="palette" size={15} /></button>
      {t.id in times && (
        <button type="button" className="icon-btn" title="Show it on the video and drag it where you want" aria-label={`Place “${t.text}” on the video`}
          onClick={() => place(times[t.id] + Math.min(0.6, t.seconds / 2))}><Icon name="sliders" size={15} /></button>
      )}
    </span>
  )
  const look = (t: Title) => open === t.id && <TextLook title={t} change={(c) => edit(t, c)} sample={t.text} />
  return (
    <>
      <Group title="Titles" icon="text">
        <div className="stack">
          <label>Opening title
            <span className="with-tools">
              <input maxLength={80} value={opening?.text ?? ''} placeholder="None" onChange={(e) => setMain('opening', e.target.value)} />
              {opening && tools(opening)}
            </span>
          </label>
          {opening && look(opening)}
          <label>Line under it
            <input maxLength={80} value={opening?.sub ?? ''} placeholder="None" disabled={!opening}
              onChange={(e) => opening && edit(opening, { sub: e.target.value || null })} />
          </label>
          <label>Closing words
            <span className="with-tools">
              <input maxLength={80} value={ending?.text ?? ''} placeholder="None" onChange={(e) => setMain('ending', e.target.value)} />
              {ending && tools(ending)}
            </span>
          </label>
          {ending && look(ending)}
          <div>
            <span className="field-label">Lettering of every title</span>
            <Segmented label="Lettering" value={plan.title_font ? ('' as TitleStyle) : plan.title_style} options={LETTERING}
              onChange={(v) => setPlan({ ...plan, title_style: v as TitleStyle, title_font: null })} />
          </div>
          <div>
            <span className="field-label">Or a font for every title</span>
            <FontPicker value={plan.title_font} onChange={(title_font) => setPlan({ ...plan, title_font })}
              sample={opening?.text ?? texts[0]?.text ?? ''} none="The lettering above" label="Title font" />
          </div>
        </div>
      </Group>
      <Group title="Text on the picture" icon="pen" aside={<button className="small" onClick={addText}><Icon name="plus" size={14} /> Add at playhead</button>}>
        {texts.length === 0 && <p className="hint">Pause the video where you want words, then press “Add at playhead”. Text stays with its shot when shots move.</p>}
        {texts.length > 0 && (
          <ul className="texts">
            {texts.map((t) => {
              const at = when(t)
              return (
                <li key={t.id} className={(at == null ? 'cut' : '') + (open === t.id ? ' open' : '')}>
                  <div className="text-row">
                    <span className="time">{at == null ? 'hidden' : time(at)}</span>
                    <input maxLength={80} value={t.text} aria-label="Text" onChange={(e) => edit(t, { text: e.target.value })} />
                    <select aria-label="How long" value={t.seconds} onChange={(e) => edit(t, { seconds: Number(e.target.value) })}>
                      {[...new Set([1.5, 2.5, 4, 6, t.seconds])].sort((a, b) => a - b).map((n) => <option key={n} value={n}>{n} s</option>)}
                    </select>
                    {tools(t)}
                    <button className="icon-btn" aria-label={`Remove “${t.text}”`} onClick={() => put(plan.titles.filter((x) => x !== t))}><Icon name="x" size={15} /></button>
                  </div>
                  {open === t.id && (
                    <>
                      <label className="row"><span className="field-label">Where</span>
                        <select aria-label="Where on the picture" value={t.x != null || t.y != null ? 'hand' : t.position}
                          onChange={(e) => edit(t, { position: e.target.value as Title['position'], x: null, y: null })}>
                          {(t.x != null || t.y != null) && <option value="hand" disabled>Where you dragged it</option>}
                          <option value="top">Top</option><option value="middle">Middle</option><option value="bottom">Bottom</option>
                        </select></label>
                      {look(t)}
                    </>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </Group>
    </>
  )
}

/** The finished video as a strip of its shots, each as wide as it lasts, with the playhead on it. */
function Timeline({ parts, now, selected, pick, thumb, montage, names, captions }: {
  parts: Span[]; now: number; selected: string | null; pick: (s: Span) => void; thumb: (c: Clip) => string; montage: boolean
  names: Record<string, string>; captions: Caption[]
}) {
  const total = parts.length ? parts[parts.length - 1].end : 0
  if (!total) return null
  const marks = Array.from({ length: Math.floor(total / (total > 60 ? 10 : 5)) + 1 }, (_, i) => i * (total > 60 ? 10 : 5))
  const said = (c: Clip) => captions.filter((x) => x.source === c.source && middle(x) >= c.start && middle(x) < c.end).map(text).join(' ')
  return (
    <div className="timeline" aria-label="Timeline of the edited video">
      <div className="ruler" aria-hidden>
        {marks.map((m) => <span key={m} style={{ left: `${(m / total) * 100}%` }}>{clock(m)}</span>)}
      </div>
      <div className={'track' + (montage ? ' shots-track' : ' talk-track')}>
        {parts.map((s, i) => {
          const c = s.clip
          const badge = c.speed_to ? 'Ramp' : c.speed < 1 ? 'Slow' : c.speed > 1 ? `${c.speed}×` : null
          return (
            <button key={s.id} className={'block' + (selected === s.id ? ' selected' : '') + (c.transition !== 'cut' ? ' joined' : '')}
              style={{ flexGrow: s.end - s.start, backgroundImage: montage ? `url(${thumb(c)})` : undefined }}
              title={`${montage ? `Shot ${i + 1}, ${names[c.source] ?? c.source}` : said(c) || 'No speech'} · ${(s.end - s.start).toFixed(1)}s`}
              onClick={() => pick(s)}>
              {montage ? <span className="block-num">{i + 1}</span> : <span className="block-words">{said(c)}</span>}
              {badge && <span className={'block-badge ' + (c.speed_to ? 'ramp' : c.speed < 1 ? 'slow' : 'fast')}>{badge}</span>}
              {c.hold > 0 && <span className="block-badge hold">Freeze</span>}
            </button>
          )
        })}
        <span className="playhead" style={{ left: `${Math.min(100, (now / total) * 100)}%` }} aria-hidden />
      </div>
    </div>
  )
}

/** The website demo's player. It has no footage: a plain screen stands in for the video, and the captions, titles and
 *  lyrics show on it in time as the playhead moves, and can be dragged anywhere on it, so the controls can be tried. */
function DemoPlayer({ plan, setPlan, parts, now, setNow, original, name, label }: {
  plan: Plan; setPlan: (p: Plan) => void; parts: Span[]; now: number; setNow: Dispatch<SetStateAction<number>>; original: Original | null
  name: string; label: (c: Clip) => string
}) {
  const [playing, setPlaying] = useState(false)
  const total = parts.length ? parts[parts.length - 1].end : 0
  useEffect(() => {
    if (!playing) return
    const timer = setInterval(() => setNow((t) => {
      if (t + 0.1 >= total) { setPlaying(false); return 0 }
      return t + 0.1
    }), 100)
    return () => clearInterval(timer)
  }, [playing, total, setNow])
  if (original)
    return (
      <div className="demo-player">
        <div className="demo-frame wide"><div className="demo-screen"><Icon name="film" size={34} /><span>Your original file plays here</span></div></div>
        <p className="demo-tag">Your file: {name}</p>
      </div>
    )
  const span = parts.find((s) => s.start <= now && now < s.end) ?? parts[parts.length - 1]
  const c = span?.clip
  const items = onScreen(plan, parts, now, setPlan, false)
  return (
    <div className="demo-player">
      <div className={'demo-frame' + (plan.letterbox ? ' bars' : '') + (plan.blackouts.some(([a, b]) => a <= now && now < b) ? ' blackout' : '')}
        style={{ aspectRatio: `${plan.width} / ${plan.height}`, ['--band' as string]: `${Math.min(100, (plan.width / 2.39 / plan.height) * 100)}%` }}>
        <div className={'demo-screen' + (items.length ? ' behind' : '')} style={{ filter: adjustCss(plan.adjust) }}>
          <Icon name="play" size={34} />
          <span>Your video plays here</span>
          {c && <small>{label(c)}</small>}
        </div>
        <TextLayer items={items} ratio={plan.width / plan.height} editing className="live" />
        {c && c.speed !== 1 && <span className="demo-speed">{c.speed_to ? 'Speed ramp' : c.speed < 1 ? 'Slow motion' : `${c.speed}×`}</span>}
      </div>
      <div className="demo-controls">
        <button className="icon-btn" aria-label={playing ? 'Pause' : 'Play'} onClick={() => setPlaying(!playing)}>
          {playing ? <svg width="18" height="18" viewBox="0 0 24 24" fill="currentColor"><rect x="6" y="5" width="4" height="14" rx="1" /><rect x="14" y="5" width="4" height="14" rx="1" /></svg>
            : <Icon name="play" />}
        </button>
        <span className="durations">{clock(now)} / {clock(total)}</span>
        <input type="range" min={0} max={total} step={0.05} value={now} aria-label="Position" onChange={(e) => setNow(Number(e.target.value))} />
        <span className="demo-tag">Demo preview: in Cineva your video plays here</span>
      </div>
    </div>
  )
}

/** Titles left empty are dropped rather than refused. */
const tidy = (p: Plan): Plan => ({ ...p, titles: p.titles.filter((t) => t.text.trim()).map((t) => ({ ...t, text: t.text.trim() })) })

type Tab = 'edit' | 'picture' | 'sound' | 'text' | 'share'

export function Editor({ project, refresh, close }: Props) {
  const [saved, setSaved] = useState<SavedPlan>()
  const [plan, setPlan] = useState<Plan>()
  const [original, setOriginal] = useState<Original | null>(null)
  const [song, setSong] = useState<Plan['music']>(null)
  const [error, setError] = useState('')
  const [ask, setAsk] = useState('')
  const [tab, setTab] = useState<Tab>('edit')
  const [now, setNow] = useState(0)
  const [selected, setSelected] = useState<string | null>(null)
  const [menu, setMenu] = useState(false)
  const [moving, setMoving] = useState(false)
  const askBox = useRef<HTMLInputElement>(null)
  const screen = useRef<HTMLDivElement>(null)
  const [box, setBox] = useState<[number, number]>([0, 0])
  useEffect(() => {
    const el = screen.current
    if (!el) return
    const watch = new ResizeObserver(() => setBox([el.clientWidth, el.clientHeight]))
    watch.observe(el)
    return () => watch.disconnect()
  })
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

  // The chosen part is shown in the list beside the timeline.
  useEffect(() => {
    if (selected) document.getElementById('part-' + selected)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [selected, tab])

  async function act(work: () => Promise<unknown>) {
    setError('')
    setMenu(false)
    try {
      await work()
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function playFrom(file: string, t: number) {
    if (DEMO) setOriginal({ file, t })
    else if (original?.file === file && video.current) {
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
    <header className="studio-head">
      <div className="title">
        <h2>{project.name}</h2>
        <button className="icon-btn" aria-label="Rename" title="Rename" onClick={rename}><Icon name="pen" size={15} /></button>
        <span className={'badge ' + status}>{{ working: 'Working', ready: 'Ready', failed: 'Failed' }[status]}</span>
      </div>
      <span className="grow" />
      {status === 'ready' && (
        <a className="button primary" href={media.download(id)}><Icon name="download" size={16} /> Download</a>
      )}
      {status !== 'working' && (
        <div className="menu-wrap">
          <button className="icon-btn" aria-label="More" aria-expanded={menu} onClick={() => setMenu(!menu)}><Icon name="more" /></button>
          {menu && (
            <div className="menu" role="menu">
              <button role="menuitem" onClick={() => { setMenu(false); rename() }}><Icon name="pen" size={15} /> Rename</button>
              {status === 'ready' && !deleted && <button role="menuitem" onClick={forget}><Icon name="copy" size={15} /> Delete originals</button>}
              <button role="menuitem" className="danger" onClick={remove}><Icon name="trash" size={15} /> Delete project</button>
            </div>
          )}
        </div>
      )}
    </header>
  )

  if (status === 'working')
    return (
      <div className="studio">
        {header}
        <div className="making" role="status">
          <span className="spinner" aria-hidden />
          <strong>{project.stage}</strong>
          <div className="bar-track"><span style={{ width: `${project.progress * 100}%` }} /></div>
          <span className="percent">{Math.round(project.progress * 100)}%</span>
          <small>You can leave this page open and carry on with something else.</small>
          <button disabled={project.stage === 'Stopping'} onClick={() => act(() => api.stop(id))}>
            {project.stage === 'Stopping' ? 'Stopping…' : 'Stop'}
          </button>
          {error && <p className="error" role="alert">{error}</p>}
        </div>
      </div>
    )

  if (deleted)
    return (
      <div className="studio">
        {header}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="studio-body single">
          <section className="stage">
            <div className="viewer">{DEMO ? <img className="still" src={media.thumb(id, project.source, 1)} alt="" />
              : <video controls key={`v${rendered}`} src={media.result(id, rendered)} />}</div>
            <p className="note">Your original files were deleted from the editor, so this video can't be changed any more.
              The finished video and its exports are kept until you delete the project.</p>
            <Exports project={project} act={act} editable={false} />
          </section>
        </div>
      </div>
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
  const sourceUrl = (file: string) => media.original(id, file, several)
  const isPhoto = (c: Clip) => project.files?.find((f) => f.file === c.source)?.kind === 'photo'
  const thumb = (c: Clip) => media.thumb(id, c.source, (c.start + c.end) / 2)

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
  const parts = plan ? spans(plan) : []
  // A shot from the middle of the video shows the colour looks: openings are often dark or plain.
  const shown = plan ? plan.clips.filter((c) => c.enabled) : []
  const cover = shown.length ? shown[Math.floor(shown.length / 2)] : plan?.clips[0] ?? null

  /** A part chosen on the timeline: the edited video jumps there, and the list shows it. */
  function pick(s: Span) {
    setSelected(s.id)
    setTab('edit')
    if (original) setOriginal(null)
    setTimeout(() => {
      if (DEMO) setNow(s.start + 0.02)
      else if (video.current) video.current.currentTime = s.start + 0.02
    })
  }

  const TABS: [Tab, string, string][] = [['edit', montage ? 'Shots' : 'Parts', 'scissors'], ['picture', 'Picture', 'palette'],
    ['sound', 'Sound', 'music'], ['text', montage ? 'Text' : 'Captions', 'text'], ['share', 'Share', 'share']]

  return (
    <div className="studio">
      {header}
      {status === 'failed' && (
        <p className="error" role="alert">
          {project.error} <button onClick={() => act(() => api.retry(id))}>Try again</button>
        </p>
      )}
      {error && <p className="error" role="alert">{error}</p>}
      {plan && saved && (
        <div className="studio-body">
          <section className="stage">
            <div className="viewer">
              <div className="viewer-top">
                <Segmented label="Which video" value={original ? 'original' : 'edited'}
                  options={[['edited', 'Edited'], ['original', several ? 'Your file' : 'Original']]}
                  onChange={(v) => setOriginal(v === 'edited' ? null : { file: original?.file ?? project.source, t: 0 })} />
                {original && several && <span className="which">{names[original.file]}</span>}
                {!DEMO && !original && (
                  <button type="button" className={'small move-text' + (moving ? ' on' : '')} aria-pressed={moving}
                    title="Drag titles, captions and lyrics anywhere on the picture"
                    onClick={() => { setMoving(!moving); video.current?.pause() }}>
                    <Icon name={moving ? 'check' : 'sliders'} size={14} /> {moving ? 'Done moving' : 'Move text'}
                  </button>
                )}
                <span className="grow" />
                <span className="durations">
                  {project.footage != null && <>{time(project.footage)} of {montage ? 'video' : 'footage'} <Icon name="right" size={13} /> </>}
                  <strong>{time(kept)}</strong>
                </span>
              </div>
              {DEMO ? (
                <DemoPlayer plan={plan} setPlan={setPlan} parts={parts} now={now} setNow={setNow} original={original}
                  name={original ? names[original.file] ?? original.file : ''}
                  label={(c) => montage ? `Shot ${parts.findIndex((x) => x.clip === c) + 1} · ${names[c.source] ?? c.source}` : time(c.start)} />
              ) : original && several && /\.jpg$/.test(original.file) ? (
                <img className="still" src={sourceUrl(original.file)} alt={names[original.file]} />
              ) : (
                <div className="screen" ref={screen}>
                <video
                  ref={video} controls key={original ? 'o' + original.file : `v${rendered}`}
                  style={{ filter: original ? undefined : adjustCss(plan.adjust, saved.plan.adjust) }}
                  onPlay={() => setMoving(false)}
                  src={original ? sourceUrl(original.file) : media.result(id, rendered)}
                  onTimeUpdate={(e) => !original && setNow(e.currentTarget.currentTime)}
                  onLoadedMetadata={(e) => {
                    if (original?.t) {
                      e.currentTarget.currentTime = original.t
                      e.currentTarget.play()
                    }
                  }}
                />
                {moving && !original && (() => {
                  // The text layer covers the picture exactly: the video is fitted inside its box.
                  const r = plan.width / plan.height
                  const w = Math.min(box[0], box[1] * r), h = w / r
                  const items = onScreen(plan, parts, now, setPlan, true)
                  return (
                    <>
                      <div className="move-veil" style={{ width: w, height: h, left: (box[0] - w) / 2, top: (box[1] - h) / 2 }}>
                        <TextLayer items={items} ratio={r} editing />
                      </div>
                      {!items.some((x) => x.key.startsWith('title')) && plan.titles.length > 0 && (
                        <p className="move-note">No title shows at this moment. Use the <Icon name="sliders" size={12} /> button beside a title, under Text, to jump to it.</p>
                      )}
                    </>
                  )
                })()}
                </div>
              )}
            </div>
            <Timeline parts={parts} now={original ? 0 : now} selected={selected} pick={pick} thumb={thumb} montage={montage}
              names={names} captions={plan.captions} />
            <form
              className="ask-bar"
              onSubmit={(e) => {
                e.preventDefault()
                const text = ask.trim()
                if (text) act(async () => { await api.revise(id, text); setAsk('') })
              }}
            >
              <div className="ask-row">
                <Icon name="wand" />
                <input
                  id="change" ref={askBox} value={ask} maxLength={600} disabled={!!changed} autoComplete="off" aria-label="Ask for a change"
                  placeholder={changed ? 'Update the video or discard your changes first' : montage
                    ? 'Ask for a change, for example: replace the last shot' : 'Ask for a change, for example: cut the intro'}
                  onChange={(e) => setAsk(e.target.value)}
                />
                <button className="primary" disabled={!ask.trim() || !!changed}>Change</button>
              </div>
              {!changed && (
                <span className="chips small">
                  {CHANGES[montage ? 'montage' : 'talking'].map((x) => (
                    <button
                      key={x} type="button" className="chip"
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
                    <ul>{project.reply.done.map((d) => <li key={d}><Icon name="check" size={15} /> {sentence(d)}</li>)}</ul>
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
            {plan.notes.some((n) => !n.startsWith('Changed: ')) && (
              <details className="notes">
                <summary><Icon name="sparkles" size={15} /> What the editor did</summary>
                {plan.notes.filter((n) => !n.startsWith('Changed: ')).map((n) => <p key={n}>{n}</p>)}
              </details>
            )}
          </section>

          <aside className="inspector">
            <div className="tabs" role="tablist">
              {TABS.map(([t, name, icon]) => (
                <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}>
                  <Icon name={icon} size={17} /><span>{name}</span>
                </button>
              ))}
            </div>
            <div className="panel" role="tabpanel">
              {tab === 'edit' && (montage ? (
                <>
                  <p className="hint">
                    Untick a shot to cut it, use the arrows to move it, or click its picture to watch that part of your file.
                    {song && ' Every shot lasts a whole number of beats, so cuts stay on the beat.'}
                  </p>
                  <ol className="shots">
                    {plan.clips.map((c, i) => (
                      <li key={c.id} id={'part-' + c.id} className={(c.enabled ? '' : 'cut') + (selected === c.id ? ' selected' : '')}>
                        <input type="checkbox" checked={c.enabled} aria-label={`Keep shot ${i + 1}`} onChange={(e) => setClip(c, e.target.checked)} />
                        <button className="shot" title="Watch this part of your file" onClick={() => playFrom(c.source, c.start)}>
                          <img src={thumb(c)} alt="" loading="lazy" />
                          <span className="shot-num">{i + 1}</span>
                        </button>
                        <div className="about">
                          <span className="name">{names[c.source] ?? c.source}</span>
                          <small>
                            {isPhoto(c) ? `Photo · ${seconds(c).toFixed(1)}s` : `${time(c.start)}–${time(c.end)} · ${seconds(c).toFixed(1)}s`}
                            {c.hold > 0 && ` · freeze ${c.hold}s`}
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
                              <label className="check">
                                <input type="checkbox" checked={!!c.reverse} onChange={(e) => setClips(plan.clips.map((x) => (x.id === c.id ? { ...x, reverse: e.target.checked } : x)))} />
                                Backwards
                              </label>
                            </span>
                          )}
                          <span className="shot-tools">
                            <select aria-label={`Effect on shot ${i + 1}`} value={c.effect ?? 'none'} disabled={!c.enabled}
                              onChange={(e) => setClips(plan.clips.map((x) => (x.id === c.id ? { ...x, effect: e.target.value as ShotEffect } : x)))}>
                              {SHOT_EFFECTS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
                            </select>
                            <select aria-label={`How shot ${i + 1} fills the frame`} value={c.fit ?? 'fill'} disabled={!c.enabled}
                              title="Fill crops the shot to the video's shape; Whole shows all of it"
                              onChange={(e) => setClips(plan.clips.map((x) => (x.id === c.id ? { ...x, fit: e.target.value as Fit } : x)))}>
                              {FITS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
                            </select>
                            <label className="check">
                              <input type="checkbox" checked={!!c.mirror} onChange={(e) => setClips(plan.clips.map((x) => (x.id === c.id ? { ...x, mirror: e.target.checked } : x)))} />
                              Flip
                            </label>
                          </span>
                        </div>
                        <div className="arrows">
                          <button className="icon-btn" aria-label={`Move shot ${i + 1} earlier`} disabled={i === 0} onClick={() => move(i, -1)}><Icon name="up" size={15} /></button>
                          <button className="icon-btn" aria-label={`Move shot ${i + 1} later`} disabled={i === plan.clips.length - 1} onClick={() => move(i, 1)}><Icon name="down" size={15} /></button>
                        </div>
                      </li>
                    ))}
                  </ol>
                </>
              ) : (
                <>
                  <p className="hint">Untick a part to cut it, tick a cut part to bring it back, click a caption to fix its words.</p>
                  <ol className="parts-list">
                    {plan.clips.map((c, i) => {
                      const head = several && (i === 0 || plan.clips[i - 1].source !== c.source)
                      const captions = plan.captions.filter((x) => x.source === c.source && middle(x) >= c.start && middle(x) < c.end)
                      const what = c.kind === 'silence' ? 'Pause' : c.kind === 'filler' ? 'Filler word' : 'No speech'
                      return (
                        <Fragment key={c.id}>
                          {head && <li className="file-head">{names[c.source] ?? c.source}</li>}
                          <li id={'part-' + c.id} className={(c.enabled ? '' : 'cut') + (selected === c.id ? ' selected' : '') + (captions.length ? '' : ' quiet-part')}>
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
              ))}

              {tab === 'picture' && (
                <>
                  <Group title="Colour look" icon="palette">
                    <div className="looks" role="radiogroup" aria-label="Colour look">
                      {LOOKS.map(([v, name]) => (
                        <button key={v} role="radio" aria-checked={plan.look === v} className="look" onClick={() => setPlan({ ...plan, look: v })}>
                          {cover && <img src={thumb(cover)} alt="" style={{ filter: LOOK_CSS[v] }} loading="lazy" />}
                          <span>{name}</span>
                        </button>
                      ))}
                    </div>
                  </Group>
                  <Adjustments plan={plan} setPlan={setPlan} />
                  <Group title="Every shot" icon="film">
                    <span className="field-label">Shape</span>
                    <Segmented label="How the shots fill the frame" value={plan.clips.every((c) => (c.fit ?? 'fill') === (plan.clips[0].fit ?? 'fill')) ? plan.clips[0].fit ?? 'fill' : ('' as Fit)}
                      options={FITS.map(([v, n]) => [v, n.replace('Fill the frame', 'Fill')] as [Fit, string])}
                      onChange={(v) => setPlan({ ...plan, clips: plan.clips.map((c) => ({ ...c, fit: v })) })} />
                    <small className="hint">Whole keeps all of a wide shot in a tall video, over a blurred copy of itself, instead of cropping it.</small>
                    <span className="field-label">Effect</span>
                    <select aria-label="Effect on every shot" value={plan.clips.every((c) => (c.effect ?? 'none') === (plan.clips[0].effect ?? 'none')) ? plan.clips[0].effect ?? 'none' : 'mixed'}
                      onChange={(e) => setPlan({ ...plan, clips: plan.clips.map((c) => ({ ...c, effect: e.target.value as ShotEffect })) })}>
                      <option value="mixed" disabled>Different on each shot</option>
                      {SHOT_EFFECTS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
                    </select>
                    <Switch label="Flip left to right" hint="A mirror image" checked={plan.clips.every((c) => c.mirror)}
                      onChange={(v) => setPlan({ ...plan, clips: plan.clips.map((c) => ({ ...c, mirror: v })) })} />
                  </Group>
                  <Group title="Transitions" icon="layers">
                    <select aria-label="Transitions" value={plan.transitions === 'auto' ? 'none' : plan.transitions}
                      onChange={(e) => setPlan({ ...plan, transitions: e.target.value as TransitionStyle })}>
                      {TRANSITIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
                    </select>
                    {montage && plan.music && (
                      <Switch label="Zooms on the beat" hint="A quick punch in on strong beats" checked={plan.beat_zooms}
                        onChange={(v) => setPlan({ ...plan, beat_zooms: v })} />
                    )}
                    {montage && plan.music && (
                      <>
                        <span className="field-label">Effects that follow the song</span>
                        <Segmented label="Effects" value={plan.intensity} options={INTENSITIES}
                          onChange={(v) => setPlan({ ...plan, intensity: v })} />
                        <small className="hint">Zoom punches on its hardest hits, jolts and flashes, the colour coming in on the drop,
                          light leaks in calm parts{plan.intensity === 'extreme' ? ', and a strobe into the drop' : ''}.</small>
                      </>
                    )}
                    <Switch label="Glow" hint="Soft light around the bright parts" checked={!!plan.glow}
                      onChange={(v) => setPlan({ ...plan, glow: v })} />
                    <Switch label="Widescreen bars" hint="Black bars above and below, as in cinema"
                      checked={!!plan.letterbox} onChange={(v) => setPlan({ ...plan, letterbox: v })} />
                    {montage && (
                      <Switch label="Camera shake" hint="The picture jolts on beat cuts and beat zooms, as in viral reels"
                        checked={!!plan.shake} onChange={(v) => setPlan({ ...plan, shake: v })} />
                    )}
                  </Group>
                  {!montage && (
                    <Group title="Speed" icon="gauge">
                      <Segmented label="Speed" value={talkSpeed}
                        options={[...([1, 1.1, 1.25, 1.5, 2].includes(talkSpeed) ? [] : [[talkSpeed, `${talkSpeed}×`] as [number, string]]),
                          [1, 'Normal'], [1.1, '1.1×'], [1.25, '1.25×'], [1.5, '1.5×'], [2, '2×']]}
                        onChange={(v) => setPlan({ ...plan, clips: plan.clips.map((c) => ({ ...c, speed: v, speed_to: null })) })} />
                      <small className="hint">The voice keeps its pitch.</small>
                    </Group>
                  )}
                  {montage && <p className="hint">Slow motion, speed ramps, steadying and each shot’s own effect are set per shot, under Shots.</p>}
                </>
              )}

              {tab === 'sound' && (
                <>
                {plan.music && song && (
                  <Group title="Part of the song" icon="music">
                    <p className="hint">The video plays the song from {clock(plan.music.start)} to {clock(plan.music.start + kept)}.</p>
                    <div className="chips small">
                      <button type="button" className="chip" onClick={() => act(() => api.revise(id, 'use an earlier part of the song'))}>Earlier part</button>
                      <button type="button" className="chip" onClick={() => act(() => api.revise(id, 'use a later part of the song'))}>Later part</button>
                      {montage && <button type="button" className="chip" onClick={() => act(() => api.revise(id, 'use the best part of the song'))}>Best part</button>}
                      <button type="button" className="chip" onClick={() => act(() => api.revise(id, 'use the song from the beginning'))}>From the start</button>
                    </div>
                    <form className="song-at" onSubmit={(e) => {
                      e.preventDefault()
                      const v = (new FormData(e.currentTarget).get('at') as string || '').trim()
                      if (/^\d{1,2}:\d{2}$|^\d+$/.test(v)) act(() => api.revise(id, `start the song at ${v.includes(':') ? v : v + ' seconds'}`))
                    }}>
                      <label>Start at <input name="at" placeholder="1:05" size={6} maxLength={6} /></label>
                      <button type="submit" className="chip">Use it</button>
                    </form>
                    {montage && <small className="hint">The shots are chosen again so the cuts land on the new part’s beat.</small>}
                  </Group>
                )}
                <Group title="Sound" icon="music">
                  {song ? (
                    <Switch label={<>Music <span className="muted">{names[song.source]}</span></>}
                      hint={montage ? 'Cut to the beat' : 'Quietly under the voice, dipping when someone speaks'}
                      checked={!!plan.music} onChange={music} />
                  ) : <p className="hint">This video was made without a song. Make a new one with a song to have music.</p>}
                  {montage
                    ? <Switch label="Whooshes" hint="On moving transitions and speed ramps, thumps on beat zooms" checked={plan.sound_effects}
                        onChange={(v) => setPlan({ ...plan, sound_effects: v })} />
                    : <Switch label="Take out background noise" hint="Hiss, hum, fans and traffic" checked={plan.clean_sound}
                        onChange={(v) => setPlan({ ...plan, clean_sound: v })} />}
                  <small className="hint">Ask “music quieter” or “make the voices louder” below the video for volume.</small>
                </Group>
                </>
              )}

              {tab === 'text' && (
                <>
                  {montage && plan.music && <Lyrics plan={plan} setPlan={setPlan} length={kept} />}
                  {!montage && (
                    <Group title="Captions" icon="text">
                      <Switch label="Show captions" checked={plan.show_captions} onChange={(v) => setPlan({ ...plan, show_captions: v })} />
                      {plan.show_captions && (
                        <>
                          <div className="style-cards" role="radiogroup" aria-label="Caption style">
                            {CAPTION_STYLES.map(([v, name]) => (
                              <button key={v} role="radio" aria-checked={plan.caption_style === v} className={'style-card s-' + v}
                                onClick={() => setPlan({ ...plan, caption_style: v as CaptionStyle })}>
                                <span className="sample">{v === 'line' ? <>the <b>whole</b> line</> : v === 'pop' ? <>THIS IS <b>HOW</b></> : <b>HOW</b>}</span>
                                <small>{name}</small>
                              </button>
                            ))}
                          </div>
                          <span className="field-label">Size</span>
                          <Segmented label="Caption size" value={plan.caption_size} options={[['small', 'Small'], ['medium', 'Medium'], ['large', 'Large']]}
                            onChange={(v) => setPlan({ ...plan, caption_size: v })} />
                          <span className="field-label">Position</span>
                          <Segmented label="Caption position" value={plan.caption_x != null || plan.caption_y != null ? ('' as Plan['caption_position']) : plan.caption_position}
                            options={[['top', 'Top'], ['middle', 'Middle'], ['bottom', 'Bottom']]}
                            onChange={(v) => setPlan({ ...plan, caption_position: v, caption_x: null, caption_y: null })} />
                          <small className="hint">{plan.caption_x != null || plan.caption_y != null
                            ? 'Placed where you dragged them.' : 'Or drag them anywhere on the video with “Move text”.'}</small>
                          <span className="field-label">Font</span>
                          <FontPicker value={plan.caption_font} onChange={(caption_font) => setPlan({ ...plan, caption_font })}
                            sample={plan.captions[0] ? text(plan.captions[0]) : ''} none="Classic (Arial)" label="Caption font" />
                          <span className="field-label">Colour of the words</span>
                          <ColourPicker value={plan.caption_color} onChange={(caption_color) => setPlan({ ...plan, caption_color })} label="Caption colour" none="White" />
                          <span className="field-label">Colour of the word being said</span>
                          <ColourPicker value={plan.caption_highlight} onChange={(caption_highlight) => setPlan({ ...plan, caption_highlight })} label="Highlight colour" none="Yellow" />
                        </>
                      )}
                    </Group>
                  )}
                  <Titles plan={plan} setPlan={setPlan} now={() => (DEMO ? now : !original && video.current ? video.current.currentTime : 0)}
                    place={(at) => {
                      if (original) setOriginal(null)
                      setNow(at)
                      setTimeout(() => { if (video.current) { video.current.pause(); video.current.currentTime = at } })
                      if (!DEMO) setMoving(true)
                    }} />
                </>
              )}

              {tab === 'share' && (
                <>
                  {status === 'ready' && (
                    <Group title="Download" icon="download">
                      <a className="button primary wide" href={media.download(id)}><Icon name="download" size={16} /> Download the video</a>
                    </Group>
                  )}
                  {status === 'ready' && <Exports project={project} act={act} editable />}
                  {saved.history.length > 1 && (
                    <Group title="Versions" icon="history">
                      <ol className="versions">
                        {[...saved.history].reverse().map((h) => (
                          <li key={h.number} className={h.number === saved.number ? 'now' : ''}>
                            <span className="v-num">{h.number}</span>
                            <span className="v-label">{h.label ?? 'Version ' + h.number}</span>
                            {h.number === saved.number ? <span className="badge ready">Now</span> : (
                              <button className="small" disabled={!!changed}
                                onClick={() => act(async () => { const old = await api.plan(id, h.number); await api.savePlan(id, old.plan, h.number) })}>
                                Go back
                              </button>
                            )}
                          </li>
                        ))}
                      </ol>
                    </Group>
                  )}
                </>
              )}
            </div>
            {changed && (
              <div className="save-bar" role="status">
                <span>Unsaved changes</span>
                <button onClick={() => setPlan(saved.plan)}>Discard</button>
                <button className="primary" onClick={() => act(() => api.savePlan(id, tidy(plan)))}>Update video</button>
              </div>
            )}
          </aside>
        </div>
      )}
    </div>
  )
}
