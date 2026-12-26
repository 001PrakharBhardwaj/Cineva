import { useEffect, useState } from 'react'
import { api, CAPTION_STYLES, LETTERING, LOOKS, TRANSITIONS, type CaptionStyle, type Look, type Options, type Preset, type PresetInfo, type Project, type TitleStyle, type TransitionStyle } from './api'

const LANGUAGES = [['', 'Detect automatically'], ['en', 'English'], ['hi', 'Hindi'], ['bn', 'Bengali'], ['ta', 'Tamil'],
  ['te', 'Telugu'], ['mr', 'Marathi'], ['ur', 'Urdu'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German'],
  ['pt', 'Portuguese'], ['ar', 'Arabic'], ['ja', 'Japanese']]
const VISUAL = /\.(mp4|mov|mkv|webm|avi|m4v|jpe?g|png|webp|bmp)$/i
const SOUND = /\.(mp3|wav|m4a|aac|ogg|flac|opus)$/i
const EXAMPLES = {
  talking: ['Under 45 seconds, fast, big captions at the top', 'Keep the ums, warm look, wide for YouTube',
    'Calm pace, black and white, no zooms', 'Pop-up captions, play it at 1.25x, clean up the audio'],
  montage: ['30 seconds, cinematic, start with the best shot', 'Energetic and colourful, 15 seconds, music only',
    'Slow and warm, like old summer memories', 'Fast, zoom transitions, zooms on the beat',
    'Highlights with slow motion, speed ramps and whooshes',
    'Birthday party, title "Happy birthday!", end with "Love you"'],
}
const isPhoto = (f: File) => /\.(jpe?g|png|webp|bmp)$/i.test(f.name)
const isVideo = (f: File) => /\.(mp4|mov|mkv|webm|avi|m4v)$/i.test(f.name)
// What the form goes back to when a preset is taken off.
const PLAIN: Partial<Options> = {
  pace: 'normal', transitions: 'auto', look: null, beat_zooms: null, open_with_best: false, keep_sound: true,
  length: 30, captions: true, caption_size: null, zooms: true, remove_fillers: true, caption_style: null,
  slow_motion: null, speed_ramps: null, steady: null, clean_sound: null, sound_effects: false,
}
// Slow motion and speed ramps, as one choice in the form.
const SPEEDS: [string, string, boolean | null, boolean | null][] = [
  ['auto', 'Chosen for the kind of video', null, null], ['none', 'None', false, false],
  ['slow', 'Slow motion on the best moments', true, false], ['ramps', 'Speed ramps', false, true],
  ['both', 'Slow motion and speed ramps', true, true],
]

/** A small preview of a chosen file, made in the browser: nothing is sent yet. */
function Preview({ file }: { file: File }) {
  const [url, setUrl] = useState('')
  useEffect(() => {
    const u = URL.createObjectURL(file)
    setUrl(u)
    return () => URL.revokeObjectURL(u)
  }, [file])
  if (!url) return <span className="thumb" />
  return isPhoto(file)
    ? <img className="thumb" src={url} alt="" />
    : <video className="thumb" src={url + '#t=1'} muted preload="metadata" />
}

export function NewVideo({ created }: { created: (p: Project) => void }) {
  const [files, setFiles] = useState<File[]>([])
  const [presets, setPresets] = useState<PresetInfo[]>([])
  const [music, setMusic] = useState<File>()
  const [reference, setReference] = useState<File>()
  const [over, setOver] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [o, setO] = useState<Options>({
    mode: 'talking', aspect: '9:16', captions: true, zooms: true, remove_fillers: true, pace: 'normal',
    language: null, length: 30, keep_sound: true, prompt: null, transitions: 'auto', preset: 'none', look: null,
    sound_effects: false,
  })
  const montage = o.mode === 'montage'
  useEffect(() => { api.presets().then(setPresets).catch(() => setPresets([])) }, [])
  const offered = presets.filter((x) => x[o.mode])
  const chosen = presets.find((x) => x.name === o.preset)

  /** A preset fills in the choices below. Any of them can still be changed by hand. */
  function pick(name: Preset) {
    const info = presets.find((x) => x.name === name)
    setO({ ...o, ...PLAIN, ...(info?.[o.mode] ?? {}), preset: name, title_style: null })
  }

  function switchTo(mode: Options['mode']) {
    const keep = presets.find((x) => x.name === o.preset)?.[mode]
    setO({ ...o, mode, ...(keep ? {} : { ...PLAIN, preset: 'none' as Preset }), ...(keep ?? {}) })
    if (mode === 'talking') setFiles((now) => now.filter(isVideo))
  }

  function add(list: FileList | null) {
    if (!list?.length) return
    const all = [...list]
    if (!montage) {
      const videos = all.filter(isVideo)
      const tune = all.find((f) => SOUND.test(f.name))
      if (tune) setMusic(tune)
      const skipped = all.length - videos.length - (tune ? 1 : 0)
      setError(skipped ? `${skipped} file(s) were not videos or music, so they were skipped.` : '')
      setFiles((now) => [...now, ...videos.filter((f) => !now.some((x) => x.name === f.name && x.size === f.size))])
      return
    }
    const song = all.find((f) => SOUND.test(f.name))
    if (song) setMusic(song)
    const picked = all.filter((f) => VISUAL.test(f.name))
    const skipped = all.length - picked.length - (song ? 1 : 0)
    setError(skipped ? `${skipped} file(s) were not videos, photos or music, so they were skipped.` : '')
    // Phones name files by the time they were taken, so name order is usually the order things happened.
    setFiles((now) => [...now, ...picked.filter((f) => !now.some((x) => x.name === f.name && x.size === f.size))]
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })))
  }

  function move(i: number, by: number) {
    const next = [...files]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    setFiles(next)
  }

  async function start(e: React.FormEvent) {
    e.preventDefault()
    setSending(true)
    setError('')
    try {
      created(montage ? await api.createMontage(files, music, o, reference) : await api.create(files, o, reference, music))
    } catch (e) {
      setError((e as Error).message)
      setSending(false)
    }
  }

  const check = (key: 'captions' | 'zooms' | 'remove_fillers' | 'keep_sound', label: string) => (
    <label className="check">
      <input type="checkbox" checked={o[key]} onChange={(e) => setO({ ...o, [key]: e.target.checked })} /> {label}
    </label>
  )
  const ready = files.length > 0
  const size = files.reduce((n, f) => n + f.size, 0) + (music ? music.size : 0)
  const speeds = SPEEDS.find(([, , slow, ramps]) => slow === (o.slow_motion ?? null) && ramps === (o.speed_ramps ?? null))?.[0] ?? 'auto'
    + (reference ? reference.size : 0)

  return (
    <form className="new" onSubmit={start}>
      <div className="toggle modes" role="group" aria-label="What are you making?">
        <button type="button" aria-pressed={!montage} onClick={() => switchTo('talking')}>Talking video</button>
        <button type="button" aria-pressed={montage} onClick={() => switchTo('montage')}>Montage of clips and photos</button>
      </div>
      <h2>{montage ? 'Make a montage' : 'Edit a talking video'}</h2>
      <p className="lead">
        {montage
          ? 'Choose videos and photos from a trip or an event, and a song if you like. The editor picks the best moments and cuts them to the beat.'
          : 'Choose a video of someone speaking, or several to join in order. The editor cuts the pauses, frames the speaker and adds captions.'}
      </p>
      {offered.length > 0 && (
        <div className="presets" role="group" aria-label="What kind of video is it?">
          <strong>What kind of video?</strong>
          <span className="examples">
            <button type="button" aria-pressed={o.preset === 'none'} onClick={() => pick('none')}>
              {montage ? 'Any montage' : 'Any talking video'}
            </button>
            {offered.map((x) => (
              <button key={x.name} type="button" aria-pressed={o.preset === x.name} onClick={() => pick(x.name)}>{x.title}</button>
            ))}
          </span>
          {chosen && <small>{chosen.blurb} The choices below are filled in for it, and you can still change them.</small>}
        </div>
      )}
      <label
        className={'drop' + (over ? ' over' : '')}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }}
      >
        <input
          key={o.mode} type="file" multiple
          accept={montage ? 'video/*,image/*,audio/*,.mkv' : 'video/*,audio/*,.mkv'}
          onChange={(e) => { add(e.target.files); e.target.value = '' }}
        />
        <strong>
          {montage
            ? files.length ? `${files.length} file(s) chosen. Drop or click to add more` : 'Drop videos and photos here, or click to choose'
            : files.length === 1 ? `${files[0].name}. Add more videos to join them` : files.length
              ? `${files.length} videos, joined in this order. Drop or click to add more` : 'Drop a video here, or click to choose'}
        </strong>
        <span>{size ? `${(size / 1e6).toFixed(1)} MB. ` : ''}Your files stay on this computer.</span>
      </label>

      {(montage ? files.length > 0 : files.length > 1) && (
        <ol className="chosen" aria-label="Chosen files, in the order they will appear">
          {files.map((f, i) => (
            <li key={f.name + f.size}>
              <Preview file={f} />
              <span className="name">{f.name}</span>
              <button type="button" aria-label={`Move ${f.name} earlier`} disabled={i === 0} onClick={() => move(i, -1)}>↑</button>
              <button type="button" aria-label={`Move ${f.name} later`} disabled={i === files.length - 1} onClick={() => move(i, 1)}>↓</button>
              <button type="button" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}>✕</button>
            </li>
          ))}
        </ol>
      )}
      <div className="song">
          <strong>Music</strong>
          <span className="name">{music ? music.name : montage ? 'No song chosen. The clips keep their own sound.'
            : 'Optional: a song to play quietly under the talking. It dips whenever someone speaks.'}</span>
          <label className="button">
            {music ? 'Change' : 'Choose a song'}
            <input type="file" accept="audio/*" hidden onChange={(e) => { if (e.target.files?.[0]) setMusic(e.target.files[0]); e.target.value = '' }} />
          </label>
          {music && <button type="button" onClick={() => setMusic(undefined)}>Remove</button>}
        </div>
      {(montage || music) && <p className="hint">Use music you have the right to use. The song is never uploaded anywhere.</p>}

      <div className="song">
        <strong>Copy a style</strong>
        <span className="name">
          {reference ? reference.name : 'Optional: a video whose editing you like. Its pace, colour, shape and captions are copied.'}
        </span>
        <label className="button">
          {reference ? 'Change' : 'Choose a video'}
          <input type="file" accept="video/*,.mkv" hidden onChange={(e) => { if (e.target.files?.[0]) setReference(e.target.files[0]); e.target.value = '' }} />
        </label>
        {reference && <button type="button" onClick={() => setReference(undefined)}>Remove</button>}
      </div>
      {reference && <p className="hint">Only its style is copied. None of its footage or music goes into your video. A written request below still wins.</p>}
      <label className="ask">
        <span><strong>Describe what you want</strong> (optional)</span>
        <textarea
          rows={2} maxLength={600} value={o.prompt ?? ''}
          placeholder={montage ? 'For example: 30 seconds, cinematic, start with the best shot' : 'For example: under a minute, fast, big captions'}
          onChange={(e) => setO({ ...o, prompt: e.target.value || null })}
        />
        <span className="examples">
          {EXAMPLES[o.mode].map((x) => (
            <button key={x} type="button" onClick={() => setO({ ...o, prompt: x })}>{x}</button>
          ))}
        </span>
        <small>The editor understands the kind of video, length, pace, shape, colour look, captions, zooms, transitions, slow motion, speed, sound and titles (put the words in quotes). Anything you write here wins over the choices below.</small>
      </label>
      <fieldset className="titles">
        <legend>Titles (optional)</legend>
        <label>Opening title
          <input maxLength={80} value={o.title ?? ''} placeholder={chosen?.hints.title ?? (montage ? 'Goa 2026' : 'How to fix a bike chain')}
            onChange={(e) => setO({ ...o, title: e.target.value || null })} />
        </label>
        <label>Line under it
          <input maxLength={80} value={o.subtitle ?? ''} placeholder={chosen?.hints.subtitle ?? 'A family trip'} disabled={!o.title}
            onChange={(e) => setO({ ...o, subtitle: e.target.value || null })} />
        </label>
        <label>Closing words
          <input maxLength={80} value={o.end_text ?? ''} placeholder={chosen?.hints.end_text ?? 'Thanks for watching'}
            onChange={(e) => setO({ ...o, end_text: e.target.value || null })} />
        </label>
        <label>Lettering
          <select value={o.title_style ?? chosen?.lettering ?? 'bold'} onChange={(e) => setO({ ...o, title_style: e.target.value as TitleStyle })}>
            {LETTERING.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
        <small>The title shows over the first seconds and the closing words over the last. You can add text at any moment once the video is made.</small>
      </fieldset>
      <div className="fields">
        <label>Shape
          <select value={o.aspect} onChange={(e) => setO({ ...o, aspect: e.target.value as Options['aspect'] })}>
            <option value="9:16">Vertical 9:16 (Reels, Shorts)</option>
            <option value="16:9">Wide 16:9 (YouTube)</option>
            <option value="1:1">Square 1:1</option>
            <option value="original">Same as the {montage ? 'first file' : 'original'}</option>
          </select>
        </label>
        <label>Colour
          <select value={o.look ?? 'none'} onChange={(e) => setO({ ...o, look: e.target.value === 'none' ? null : e.target.value as Look })}>
            {LOOKS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
        <label>Pace
          <select value={o.pace} onChange={(e) => setO({ ...o, pace: e.target.value as Options['pace'] })}>
            {montage ? (
              <>
                <option value="relaxed">Relaxed: long shots</option>
                <option value="normal">Normal</option>
                <option value="fast">Fast: quick cuts</option>
              </>
            ) : (
              <>
                <option value="relaxed">Relaxed: cut long pauses only</option>
                <option value="normal">Normal</option>
                <option value="fast">Fast: cut almost every pause</option>
              </>
            )}
          </select>
        </label>
        {montage ? (
          <>
            <label>Length
              <select value={o.length} onChange={(e) => setO({ ...o, length: Number(e.target.value) })}>
                {[15, 30, 45, 60, 90].map((n) => <option key={n} value={n}>About {n} seconds</option>)}
              </select>
            </label>
            <label>Transitions
              <select value={o.transitions} onChange={(e) => setO({ ...o, transitions: e.target.value as TransitionStyle })}>
                <option value="auto">Chosen for the pace</option>
                {TRANSITIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
            <label>Speed effects
              <select value={speeds} onChange={(e) => {
                const [, , slow_motion, speed_ramps] = SPEEDS.find(([v]) => v === e.target.value)!
                setO({ ...o, slow_motion, speed_ramps })
              }}>
                {SPEEDS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
          </>
        ) : (
          <>
          {files.length > 1 && (
            <label>Between files
              <select value={o.transitions === 'auto' ? 'between' : o.transitions}
                onChange={(e) => setO({ ...o, transitions: e.target.value as TransitionStyle })}>
                <option value="between">A dissolve</option>
                <option value="none">Straight cuts</option>
                <option value="fade_black">Fade through black</option>
              </select>
            </label>
          )}
          {o.captions && (
            <label>Caption style
              <select value={o.caption_style ?? chosen?.talking?.caption_style ?? 'line'}
                onChange={(e) => setO({ ...o, caption_style: e.target.value as CaptionStyle })}>
                {CAPTION_STYLES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
          )}
          <label>Spoken language
            <select value={o.language ?? ''} onChange={(e) => setO({ ...o, language: e.target.value || null })}>
              {LANGUAGES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
            </select>
          </label>
          </>
        )}
      </div>
      <div className="checks">
        {montage ? (
          <>
            {check('zooms', 'Add slow zooms')}
            {music && check('keep_sound', 'Keep the clips’ own sound, quietly, under the song')}
            <label className="check">
              <input type="checkbox" checked={o.steady !== false} onChange={(e) => setO({ ...o, steady: e.target.checked ? null : false })} />
              Steady shaky shots
            </label>
            <label className="check">
              <input type="checkbox" checked={!!o.sound_effects} onChange={(e) => setO({ ...o, sound_effects: e.target.checked })} />
              Whooshes on moving transitions
            </label>
          </>
        ) : (
          <>
            {check('captions', 'Add captions')}
            {check('zooms', 'Add zooms')}
            {check('remove_fillers', 'Cut “um” and “uh”')}
            <label className="check">
              <input type="checkbox" checked={o.clean_sound !== false} onChange={(e) => setO({ ...o, clean_sound: e.target.checked ? null : false })} />
              Take out background noise
            </label>
          </>
        )}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary big" disabled={!ready || sending}>
        {sending ? 'Copying the files…' : montage ? 'Make montage' : 'Auto edit'}
      </button>
    </form>
  )
}
