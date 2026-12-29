import { useEffect, useRef, useState } from 'react'
import {
  api, CAPTION_STYLES, INTENSITIES, LETTERING, LOOKS, size as bytes, TRANSITIONS, type CaptionStyle, type Intensity, type Look, type Options, type Preset,
  type PresetInfo, type Project, type TitleStyle, type TransitionStyle,
} from './api'
import { FONTS, FontPicker } from './text'
import { Icon, Segmented, Switch } from './ui'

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
    'Viral Instagram edit: flashes, glitches and camera shake on the beat', 'Vintage film look with grain',
    'Lyric edit with pink lyrics, neon night look',
    'Cinematic music video edit with black bars',
    'Extreme effects, glow, 20 seconds',
    'Birthday party, title "Happy birthday!", end with "Love you"'],
}
const isPhoto = (f: File) => /\.(jpe?g|png|webp|bmp)$/i.test(f.name)
const isVideo = (f: File) => /\.(mp4|mov|mkv|webm|avi|m4v)$/i.test(f.name)
// What the form goes back to when a preset is taken off.
const PLAIN: Partial<Options> = {
  pace: 'normal', transitions: 'auto', look: null, beat_zooms: null, open_with_best: false, keep_sound: true,
  length: 30, captions: true, caption_size: null, zooms: true, remove_fillers: true, caption_style: null,
  slow_motion: null, speed_ramps: null, steady: null, clean_sound: null, sound_effects: false, shake: false, lyrics: null, letterbox: null, energy_cuts: null, intensity: null, glow: null,
}
// Slow motion and speed ramps, as one choice in the form.
const SPEEDS: [string, string, boolean | null, boolean | null][] = [
  ['auto', 'Chosen for the kind of video', null, null], ['none', 'None', false, false],
  ['slow', 'Slow motion on the best moments', true, false], ['ramps', 'Speed ramps', false, true],
  ['both', 'Slow motion and speed ramps', true, true],
]
const SHAPES: [Options['aspect'], string, string][] = [['9:16', 'Vertical', 'Reels, Shorts, TikTok'], ['16:9', 'Wide', 'YouTube'],
  ['1:1', 'Square', 'Instagram posts'], ['original', 'As filmed', 'Same as the first file']]
const STEPS = ['Footage', 'Style', 'Extras']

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

/** A file the video can have besides the footage: a song, or a video whose style is copied. */
const mmss = (t: number) => `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, '0')}`

/** Which part of the song the video uses: Cineva's choice, its beginning, or a part dragged on its waveform. */
function SongPart({ file, length, o, set }: { file: File; length: number; o: Options; set: (x: Partial<Options>) => void }) {
  const [bars, setBars] = useState<number[]>([])
  const [duration, setDuration] = useState(0)
  const [playing, setPlaying] = useState(false)
  const audio = useRef<HTMLAudioElement | null>(null)
  const strip = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let live = true
    const url = URL.createObjectURL(file)
    audio.current = new Audio(url)
    file.arrayBuffer().then((b) => new AudioContext().decodeAudioData(b)).then((buf) => {
      if (!live) return
      const data = buf.getChannelData(0)
      const n = 160
      const step = Math.floor(data.length / n)
      const out: number[] = []
      for (let i = 0; i < n; i++) {
        let sum = 0
        for (let j = i * step; j < (i + 1) * step; j += 16) sum += data[j] * data[j]
        out.push(Math.sqrt(sum / (step / 16)))
      }
      const top = Math.max(...out, 1e-6)
      setBars(out.map((v) => v / top))
      setDuration(buf.duration)
    }).catch(() => setDuration(0))
    return () => { live = false; audio.current?.pause(); URL.revokeObjectURL(url) }
  }, [file])
  const mode = o.song_start != null ? 'choose' : o.song_part === 'start' ? 'start' : 'auto'
  const span = Math.min(length, duration || length)
  const start = Math.min(o.song_start ?? 0, Math.max(0, duration - span))
  function place(clientX: number) {
    const box = strip.current?.getBoundingClientRect()
    if (!box || !duration) return
    const t = ((clientX - box.left) / box.width) * duration - span / 2
    set({ song_part: null, song_start: Math.round(Math.max(0, Math.min(duration - span, t)) * 10) / 10 })
  }
  function preview() {
    const a = audio.current
    if (!a) return
    if (playing) { a.pause(); setPlaying(false); return }
    a.currentTime = mode === 'choose' ? start : 0
    a.play().then(() => setPlaying(true)).catch(() => {})
    const stop = () => { if (a.currentTime >= (mode === 'choose' ? start : 0) + span) { a.pause(); setPlaying(false); a.removeEventListener('timeupdate', stop) } }
    a.addEventListener('timeupdate', stop)
    a.onpause = () => setPlaying(false)
  }
  return (
    <div className="song-part">
      <span className="field-label">Part of the song</span>
      <Segmented label="Part of the song" value={mode}
        options={[['auto', 'Cineva chooses'], ['start', 'From the start'], ['choose', 'Choose the part']]}
        onChange={(v) => set(v === 'auto' ? { song_part: null, song_start: null } : v === 'start' ? { song_part: 'start', song_start: null }
          : { song_part: null, song_start: o.song_start ?? 0 })} />
      {mode === 'auto' && <small className="hint">Its strongest stretch, usually the chorus or the drop (a lyric edit opens on the first sung line).</small>}
      {mode === 'choose' && (
        <>
          <div className="wave" ref={strip} role="slider" aria-label="Where the song starts" tabIndex={0}
            aria-valuemin={0} aria-valuemax={Math.round(duration)} aria-valuenow={Math.round(start)}
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); place(e.clientX) }}
            onPointerMove={(e) => { if (e.buttons) place(e.clientX) }}
            onKeyDown={(e) => {
              if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
                e.preventDefault()
                const t = start + (e.key === 'ArrowRight' ? 1 : -1)
                set({ song_part: null, song_start: Math.max(0, Math.min(duration - span, t)) })
              }
            }}>
            {bars.map((v, i) => <span key={i} style={{ height: `${12 + v * 88}%` }} />)}
            {duration > 0 && <div className="wave-box" style={{ left: `${(start / duration) * 100}%`, width: `${(span / duration) * 100}%` }} />}
          </div>
          <div className="wave-foot">
            <span>{duration ? `${mmss(start)} – ${mmss(start + span)} of ${mmss(duration)}` : 'Reading the song…'}</span>
            <button type="button" className="chip" onClick={preview} disabled={!duration}>{playing ? 'Stop' : 'Listen to this part'}</button>
          </div>
          <small className="hint">Drag along the song, or use the arrow keys. The cuts still land on its beat.</small>
        </>
      )}
    </div>
  )
}

function Extra({ icon, title, file, empty, accept, choose, clear, label }: {
  icon: string; title: string; file?: File; empty: string; accept: string; choose: (f: File) => void; clear: () => void; label: string
}) {
  return (
    <div className={'extra' + (file ? ' set' : '')}>
      <span className="extra-icon"><Icon name={icon} /></span>
      <span className="extra-text">
        <strong>{title}</strong>
        <small>{file ? file.name : empty}</small>
      </span>
      <label className="button">
        {file ? 'Change' : label}
        <input type="file" accept={accept} hidden onChange={(e) => { if (e.target.files?.[0]) choose(e.target.files[0]); e.target.value = '' }} />
      </label>
      {file && <button type="button" className="icon-btn" aria-label={`Remove ${title.toLowerCase()}`} onClick={clear}><Icon name="x" /></button>}
    </div>
  )
}

export function NewVideo({ created, mode = 'talking' }: { created: (p: Project) => void; mode?: Options['mode'] }) {
  const [files, setFiles] = useState<File[]>([])
  const [presets, setPresets] = useState<PresetInfo[]>([])
  const [music, setMusic] = useState<File>()
  const [reference, setReference] = useState<File>()
  const [over, setOver] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [step, setStep] = useState(0)
  const [o, setO] = useState<Options>({
    mode, aspect: '9:16', captions: true, zooms: true, remove_fillers: true, pace: 'normal',
    language: null, length: 30, keep_sound: true, prompt: null, transitions: 'auto', preset: 'none', look: null,
    sound_effects: false,
  })
  const montage = o.mode === 'montage'
  useEffect(() => { api.presets().then(setPresets).catch(() => setPresets([])) }, [])
  const offered = presets.filter((x) => x[o.mode])
  const chosen = presets.find((x) => x.name === o.preset)

  /** A preset fills in the choices on the next step. Any of them can still be changed by hand. */
  function pick(name: Preset) {
    const info = presets.find((x) => x.name === name)
    setO({ ...o, ...PLAIN, ...(info?.[o.mode] ?? {}), preset: name, title_style: null })
  }

  function switchTo(next: Options['mode']) {
    const keep = presets.find((x) => x.name === o.preset)?.[next]
    setO({ ...o, mode: next, ...(keep ? {} : { ...PLAIN, preset: 'none' as Preset }), ...(keep ?? {}) })
    if (next === 'talking') setFiles((now) => now.filter(isVideo))
  }

  function add(list: FileList | null) {
    if (!list?.length) return
    const all = [...list]
    const song = all.find((f) => SOUND.test(f.name))
    if (song) setMusic(song)
    const picked = all.filter(montage ? (f: File) => VISUAL.test(f.name) : isVideo)
    const skipped = all.length - picked.length - (song ? 1 : 0)
    setError(skipped ? `${skipped} file(s) were not ${montage ? 'videos, photos' : 'videos'} or music, so they were skipped.` : '')
    const fresh = (now: File[]) => [...now, ...picked.filter((f) => !now.some((x) => x.name === f.name && x.size === f.size))]
    // Phones name files by the time they were taken, so name order is usually the order things happened.
    setFiles((now) => montage ? fresh(now).sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true })) : fresh(now))
  }

  function move(i: number, by: number) {
    const next = [...files]
    ;[next[i], next[i + by]] = [next[i + by], next[i]]
    setFiles(next)
  }

  async function start() {
    setSending(true)
    setError('')
    try {
      created(montage ? await api.createMontage(files, music, o, reference) : await api.create(files, o, reference, music))
    } catch (e) {
      setError((e as Error).message)
      setSending(false)
    }
  }

  const ready = files.length > 0
  const total = files.reduce((n, f) => n + f.size, 0) + (music?.size ?? 0) + (reference?.size ?? 0)
  const speeds = SPEEDS.find(([, , slow, ramps]) => slow === (o.slow_motion ?? null) && ramps === (o.speed_ramps ?? null))?.[0] ?? 'auto'
  const set = (change: Partial<Options>) => setO({ ...o, ...change })
  const last = step === STEPS.length - 1

  const footage = (
    <>
      <div className="mode-cards" role="radiogroup" aria-label="What are you making?">
        {([['talking', 'talk', 'Talking video', 'Someone speaking. Pauses cut, speaker framed, captions added.'],
          ['montage', 'film', 'Montage', 'Clips and photos from a trip or event, cut to the beat of a song.']] as const).map(([m, icon, title, text]) => (
          <button key={m} type="button" role="radio" aria-checked={o.mode === m} className="mode-card" onClick={() => switchTo(m)}>
            <Icon name={icon} size={22} />
            <strong>{title}</strong>
            <small>{text}</small>
          </button>
        ))}
      </div>
      {offered.length > 0 && (
        <div className="presets" role="group" aria-label="What kind of video is it?">
          <span className="field-label">What kind of video?</span>
          <span className="chips">
            <button type="button" className="chip" aria-pressed={o.preset === 'none'} onClick={() => pick('none')}>
              {montage ? 'Any montage' : 'Any talking video'}
            </button>
            {offered.map((x) => (
              <button key={x.name} type="button" className="chip" aria-pressed={o.preset === x.name} onClick={() => pick(x.name)}>{x.title}</button>
            ))}
          </span>
          {chosen && <small className="hint">{chosen.blurb} Its choices are filled in on the next step.</small>}
        </div>
      )}
      <label
        className={'drop' + (over ? ' over' : '') + (ready ? ' has' : '')}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); add(e.dataTransfer.files) }}
      >
        <input
          key={o.mode} type="file" multiple
          accept={montage ? 'video/*,image/*,audio/*,.mkv' : 'video/*,audio/*,.mkv'}
          onChange={(e) => { add(e.target.files); e.target.value = '' }}
        />
        <span className="drop-icon"><Icon name="upload" size={26} /></span>
        <strong>
          {montage
            ? files.length ? `${files.length} file(s) chosen. Drop or click to add more` : 'Drop videos and photos here, or click to choose'
            : files.length === 1 ? `${files[0].name}. Add more videos to join them` : files.length
              ? `${files.length} videos, joined in this order. Drop or click to add more` : 'Drop a video here, or click to choose'}
        </strong>
        <span>{total ? `${bytes(total)} · ` : ''}Your files stay on this computer.</span>
      </label>
      {(montage ? files.length > 0 : files.length > 1) && (
        <ol className="chosen" aria-label="Chosen files, in the order they will appear">
          {files.map((f, i) => (
            <li key={f.name + f.size}>
              <span className="num">{i + 1}</span>
              <Preview file={f} />
              <span className="name">{f.name}</span>
              <button type="button" className="icon-btn" aria-label={`Move ${f.name} earlier`} disabled={i === 0} onClick={() => move(i, -1)}><Icon name="up" size={16} /></button>
              <button type="button" className="icon-btn" aria-label={`Move ${f.name} later`} disabled={i === files.length - 1} onClick={() => move(i, 1)}><Icon name="down" size={16} /></button>
              <button type="button" className="icon-btn" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}><Icon name="x" size={16} /></button>
            </li>
          ))}
        </ol>
      )}
      <Extra icon="music" title="Music" file={music} label="Choose a song" accept="audio/*" choose={setMusic} clear={() => setMusic(undefined)}
        empty={montage ? 'Optional. Without a song, the clips keep their own sound.' : 'Optional: plays quietly under the talking and dips whenever someone speaks.'} />
      {music && <p className="hint">Use music you have the right to use. The song never leaves this computer.</p>}
      {music && <SongPart file={music} length={montage ? o.length : 30} o={o} set={set} />}
      {montage && music && (
        <div className="lyrics-field">
          <Switch label="Show the song’s lyrics" hint="Word by word as they are sung, with a new shot on every line (a lyric edit)"
            checked={o.lyrics ?? o.preset === 'lyric'} onChange={(v) => set({ lyrics: v })} />
          {(o.lyrics ?? o.preset === 'lyric') && (
            <label className="ask">
              <span className="field-label">Lyrics <em>recommended</em></span>
              <textarea rows={5} maxLength={6000} value={o.lyrics_text ?? ''}
                placeholder={'Paste the lyrics, one line per line, for example:\nRaat ki roshni mein\nHum chalte rahe'}
                onChange={(e) => set({ lyrics_text: e.target.value || null })} />
              <small className="hint">They are shown exactly as you write them (Hinglish works) and timed to the singing.
                Left empty, Cineva writes down what it hears, which is harder to get right in songs. You can correct any line afterwards.</small>
            </label>
          )}
          {(o.lyrics ?? o.preset === 'lyric') && (
            <div className="field-font">
              <span className="field-label">Lyrics font <em>optional</em></span>
              <FontPicker value={o.lyric_font} onChange={(lyric_font) => set({ lyric_font })}
                sample={(o.lyrics_text ?? '').split('\n')[0] || 'Raat ki roshni'} none="Cineva’s lyric lettering" label="Lyrics font" />
            </div>
          )}
        </div>
      )}
    </>
  )

  const style = (
    <>
      <label className="ask">
        <span className="field-label">Describe what you want <em>optional</em></span>
        <textarea
          rows={3} maxLength={600} value={o.prompt ?? ''}
          placeholder={montage ? 'For example: 30 seconds, cinematic, start with the best shot' : 'For example: under a minute, fast, big captions'}
          onChange={(e) => set({ prompt: e.target.value || null })}
        />
        <span className="chips small">
          {EXAMPLES[o.mode].map((x) => (
            <button key={x} type="button" className="chip" onClick={() => set({ prompt: x })}>{x}</button>
          ))}
        </span>
        <small className="hint">The editor understands the kind of video, length, pace, shape, colour, captions, zooms, transitions, slow motion,
          speed, sound and titles (put the words in quotes). What you write wins over the choices below.</small>
      </label>
      <div className="field">
        <span className="field-label">Shape</span>
        <div className="shapes" role="radiogroup" aria-label="Shape">
          {SHAPES.map(([v, name, use]) => (
            <button key={v} type="button" role="radio" aria-checked={o.aspect === v} className="shape" onClick={() => set({ aspect: v })}>
              <span className={'frame f' + v.replace(':', '-')} aria-hidden />
              <strong>{name}</strong>
              <small>{use}</small>
            </button>
          ))}
        </div>
      </div>
      <div className="fields">
        <label>Colour
          <select value={o.look ?? 'none'} onChange={(e) => set({ look: e.target.value === 'none' ? null : e.target.value as Look })}>
            {LOOKS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
        <label>Pace
          <select value={o.pace} onChange={(e) => set({ pace: e.target.value as Options['pace'] })}>
            <option value="relaxed">{montage ? 'Relaxed: long shots' : 'Relaxed: cut long pauses only'}</option>
            <option value="normal">Normal</option>
            <option value="fast">{montage ? 'Fast: quick cuts' : 'Fast: cut almost every pause'}</option>
          </select>
        </label>
        {montage ? (
          <>
            <label>Length
              <select value={o.length} onChange={(e) => set({ length: Number(e.target.value) })}>
                {[15, 30, 45, 60, 90].map((n) => <option key={n} value={n}>About {n} seconds</option>)}
              </select>
            </label>
            <label>Transitions
              <select value={o.transitions} onChange={(e) => set({ transitions: e.target.value as TransitionStyle })}>
                <option value="auto">Chosen for the pace</option>
                {TRANSITIONS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
            <label>Speed effects
              <select value={speeds} onChange={(e) => {
                const [, , slow_motion, speed_ramps] = SPEEDS.find(([v]) => v === e.target.value)!
                set({ slow_motion, speed_ramps })
              }}>
                {SPEEDS.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
          </>
        ) : (
          <>
            {files.length > 1 && (
              <label>Between files
                <select value={o.transitions === 'auto' ? 'between' : o.transitions} onChange={(e) => set({ transitions: e.target.value as TransitionStyle })}>
                  <option value="between">A dissolve</option>
                  <option value="none">Straight cuts</option>
                  <option value="fade_black">Fade through black</option>
                </select>
              </label>
            )}
            <label>Spoken language
              <select value={o.language ?? ''} onChange={(e) => set({ language: e.target.value || null })}>
                {LANGUAGES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
              </select>
            </label>
          </>
        )}
      </div>
      {montage && music && (
        <div className="field">
          <span className="field-label">Effects that follow the song</span>
          <Segmented label="Effects" value={o.intensity ?? chosen?.montage?.intensity ?? (o.pace === 'fast' ? 'bold' : o.pace === 'normal' ? 'subtle' : 'off')}
            options={INTENSITIES} onChange={(v) => set({ intensity: v as Intensity })} />
          <small className="hint">Placed by the song itself: punches on its hits, flashes and the colour coming in on the drop, light leaks where it is calm.</small>
        </div>
      )}
      {!montage && o.captions && (
        <div className="field">
          <span className="field-label">Caption style</span>
          <Segmented label="Caption style" value={o.caption_style ?? chosen?.talking?.caption_style ?? 'line'}
            options={CAPTION_STYLES} onChange={(v) => set({ caption_style: v as CaptionStyle })} />
          <span className="field-label">Caption font</span>
          <FontPicker value={o.caption_font} onChange={(caption_font) => set({ caption_font })} sample="This is how" none="Classic (Arial)" label="Caption font" />
        </div>
      )}
      <div className="switches">
        {montage ? (
          <>
            <Switch label="Slow zooms" hint="A gentle push in on shots and photos" checked={o.zooms} onChange={(v) => set({ zooms: v })} />
            {music && <Switch label="Keep the clips’ own sound" hint="Quietly, under the song" checked={o.keep_sound} onChange={(v) => set({ keep_sound: v })} />}
            <Switch label="Steady shaky shots" checked={o.steady !== false} onChange={(v) => set({ steady: v ? null : false })} />
            <Switch label="Whooshes" hint="On moving transitions and speed ramps" checked={!!o.sound_effects} onChange={(v) => set({ sound_effects: v })} />
            <Switch label="Camera shake" hint="Jolts on the beat, as in viral reels" checked={!!o.shake} onChange={(v) => set({ shake: v })} />
            <Switch label="Widescreen bars" hint="Black bars above and below, as in cinema" checked={!!o.letterbox} onChange={(v) => set({ letterbox: v })} />
            <Switch label="Glow" hint="Soft light around the bright parts" checked={!!o.glow} onChange={(v) => set({ glow: v })} />
            {music && <Switch label="Cut to the song’s energy" hint="Long shots where it is calm, bursts of quick shots on its hardest hits, black before the drop"
              checked={o.energy_cuts ?? o.preset === 'cinematic'} onChange={(v) => set({ energy_cuts: v })} />}
          </>
        ) : (
          <>
            <Switch label="Captions" checked={o.captions} onChange={(v) => set({ captions: v })} />
            <Switch label="Zooms" hint="Punch in and out between sentences" checked={o.zooms} onChange={(v) => set({ zooms: v })} />
            <Switch label="Cut “um” and “uh”" checked={o.remove_fillers} onChange={(v) => set({ remove_fillers: v })} />
            <Switch label="Take out background noise" checked={o.clean_sound !== false} onChange={(v) => set({ clean_sound: v ? null : false })} />
          </>
        )}
      </div>
    </>
  )

  const extras = (
    <>
      <fieldset className="titles">
        <legend>Titles <em>optional</em></legend>
        <label>Opening title
          <input maxLength={80} value={o.title ?? ''} placeholder={chosen?.hints.title ?? (montage ? 'Goa 2026' : 'How to fix a bike chain')}
            onChange={(e) => set({ title: e.target.value || null })} />
        </label>
        <label>Line under it
          <input maxLength={80} value={o.subtitle ?? ''} placeholder={chosen?.hints.subtitle ?? 'A family trip'} disabled={!o.title}
            onChange={(e) => set({ subtitle: e.target.value || null })} />
        </label>
        <label>Closing words
          <input maxLength={80} value={o.end_text ?? ''} placeholder={chosen?.hints.end_text ?? 'Thanks for watching'}
            onChange={(e) => set({ end_text: e.target.value || null })} />
        </label>
        <label>Lettering
          <select value={o.title_style ?? chosen?.lettering ?? 'bold'} disabled={!!o.title_font} onChange={(e) => set({ title_style: e.target.value as TitleStyle })}>
            {LETTERING.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
        <div className="field-font">
          <span className="field-label">Or a font <em>{FONTS.length} to choose from</em></span>
          <FontPicker value={o.title_font} onChange={(title_font) => set({ title_font })} sample={o.title || chosen?.hints.title || ''}
            none="The lettering above" label="Title font" />
        </div>
        <small className="hint">The title shows over the first seconds and the closing words over the last. You can add text at any moment once the video is made.</small>
      </fieldset>
      <Extra icon="copy" title="Copy a style" file={reference} label="Choose a video" accept="video/*,.mkv" choose={setReference}
        clear={() => setReference(undefined)}
        empty="Optional: a video whose editing you like. Its pace, colour, shape and captions are copied." />
      {reference && <p className="hint">Only its style is copied. None of its footage or music goes into your video. A written request still wins.</p>}
    </>
  )

  return (
    <form className="new" onSubmit={(e) => { e.preventDefault(); if (last) start(); else setStep(step + 1) }}>
      <header className="new-head">
        <div>
          <h2>{montage ? 'New montage' : 'New talking video'}</h2>
          <p className="lead">
            {montage ? 'The editor picks the best moments and cuts them to the beat.'
              : 'The editor cuts the pauses, frames the speaker and adds captions.'}
          </p>
        </div>
        <ol className="stepper" aria-label="Steps">
          {STEPS.map((name, i) => (
            <li key={name}>
              <button type="button" aria-current={i === step ? 'step' : undefined} className={i < step ? 'done' : ''}
                disabled={i > 0 && !ready} onClick={() => setStep(i)}>
                <span className="step-num">{i < step ? <Icon name="check" size={14} /> : i + 1}</span>{name}
              </button>
            </li>
          ))}
        </ol>
      </header>
      <div className="step-body">{[footage, style, extras][step]}</div>
      {error && <p className="error" role="alert">{error}</p>}
      <footer className="step-foot">
        {step > 0 && <button type="button" onClick={() => setStep(step - 1)}><Icon name="left" size={16} /> Back</button>}
        <span className="grow" />
        {!ready && <small className="hint">{montage ? 'Add some videos or photos to go on' : 'Add a video to go on'}</small>}
        {ready && !last && (
          <button type="button" className="ghost" disabled={sending} onClick={start}>
            <Icon name="sparkles" size={16} /> Make it now
          </button>
        )}
        <button className="primary big" disabled={!ready || sending}>
          {sending ? 'Copying the files…' : last ? <><Icon name="sparkles" size={16} /> {montage ? 'Make montage' : 'Auto edit'}</>
            : <>Next: {STEPS[step + 1]} <Icon name="right" size={16} /></>}
        </button>
      </footer>
    </form>
  )
}
