/** The website demo: a pretend editor that answers like the real one, so visitors can click through Cineva's screens.
 *  Nothing is uploaded or made. Pictures are drawn here, and changes that would need a render are explained instead. */
import type {
  Caption, Clip, ExportFile, Options, Plan, PresetInfo, Project, ProjectFile, Quality, SavedPlan, Settings, Shape, System, Title,
} from './api'

const PRESETS: PresetInfo[] = [{"name": "travel", "title": "Travel", "blurb": "Scenery first: steady, sharp shots, slow motion, smooth dissolves and vivid colour.", "lettering": "elegant", "hints": {"title": "Goa 2026", "subtitle": "A family trip"}, "montage": {"pace": "normal", "transitions": "smooth", "look": "vivid", "beat_zooms": false, "open_with_best": true, "length": 30, "slow_motion": true, "steady": true}}, {"name": "vlog", "title": "Vlog", "blurb": "People talking: quick pace, big pop-up captions, clean sound.", "lettering": "bold", "hints": {"title": "Day 1 in Goa", "end_text": "See you tomorrow!"}, "talking": {"pace": "fast", "captions": true, "caption_size": "large", "zooms": true, "remove_fillers": true, "transitions": "between", "caption_style": "pop", "clean_sound": true}, "montage": {"pace": "normal", "transitions": "dynamic", "keep_sound": true, "beat_zooms": false, "length": 45}}, {"name": "birthday", "title": "Birthday or party", "blurb": "Faces and smiles first, warm colour, soft dissolves, zooms on the beat.", "lettering": "elegant", "hints": {"title": "Happy birthday, Riya!", "subtitle": "21 today"}, "montage": {"pace": "normal", "transitions": "smooth", "look": "warm", "beat_zooms": true, "open_with_best": true, "keep_sound": true, "length": 45, "slow_motion": true}}, {"name": "promo", "title": "Promo or ad", "blurb": "Short and punchy: fast cuts, speed ramps, whooshes, bright colour, best shots first and last.", "lettering": "bold", "hints": {"title": "Cafe Lila", "end_text": "Open daily, 8am to 10pm"}, "montage": {"pace": "fast", "transitions": "dynamic", "look": "bright", "beat_zooms": true, "open_with_best": true, "keep_sound": false, "length": 15, "speed_ramps": true, "sound_effects": true, "intensity": "bold"}}, {"name": "highlights", "title": "Highlights", "blurb": "Sport or action: slow motion, speed ramps and whooshes, best moments first and last.", "lettering": "bold", "hints": {"title": "Season highlights"}, "montage": {"pace": "fast", "transitions": "dynamic", "look": "cinematic", "beat_zooms": true, "open_with_best": true, "length": 30, "slow_motion": true, "speed_ramps": true, "sound_effects": true, "intensity": "bold"}}, {"name": "viral", "title": "Viral reel", "blurb": "The trending reel edit: the best moment first as a hook, hard cuts on the beat, velocity ramps, camera shake, white flashes and glitches, punchy colour.", "lettering": "bold", "hints": {"title": "Wait for it…"}, "talking": {"pace": "fast", "captions": true, "caption_size": "large", "zooms": true, "remove_fillers": true, "transitions": "none", "caption_style": "word", "clean_sound": true}, "montage": {"pace": "fast", "transitions": "viral", "look": "vivid", "beat_zooms": true, "open_with_best": true, "keep_sound": false, "length": 15, "slow_motion": true, "speed_ramps": true, "sound_effects": true, "shake": true, "intensity": "extreme"}}, {"name": "lyric", "title": "Lyric edit", "blurb": "The song's words appear as they are sung, word by word, in elegant lettering beside you; a new shot comes with every line. Paste the lyrics for exact words.", "lettering": "elegant", "hints": {"title": "Night rides"}, "montage": {"pace": "normal", "transitions": "none", "look": "cinematic", "beat_zooms": false, "open_with_best": false, "keep_sound": false, "length": 20, "slow_motion": false, "speed_ramps": false, "steady": false, "sound_effects": false, "lyrics": true, "intensity": "off"}}, {"name": "cinematic", "title": "Cinematic", "blurb": "Cut like a music video: widescreen bars, a cold night look, long shots where the song is calm, bursts of very quick shots on its hardest hits, and a moment of black just before the drop.", "lettering": "elegant", "hints": {"title": "Midnight run"}, "montage": {"pace": "normal", "transitions": "none", "look": "teal_night", "beat_zooms": false, "open_with_best": false, "keep_sound": false, "length": 30, "slow_motion": true, "speed_ramps": false, "sound_effects": false, "letterbox": true, "energy_cuts": true, "intensity": "subtle"}}]

// ---- pictures: the demo has no footage, so every picture is a plain tile in Cineva's colours

const TILES: [string, string][] = [['#2a2f6e', '#3a2a6e'], ['#1f3b5c', '#24506e'], ['#33295e', '#4a2c6e'], ['#1d4152', '#21566a'],
  ['#2c2c58', '#3b3f7a'], ['#283a63', '#2f4f80']]

/** A plain tile for a file: a soft gradient and a small sign of what kind of file it is. Nothing is drawn to look like footage. */
export function demoArt(file: string, _t = 0): string {
  const n = [...file].reduce((h, ch) => h + ch.charCodeAt(0), 0) % TILES.length
  const [a, b] = TILES[n]
  const sign = file.endsWith('.jpg')
    ? '<rect x="142" y="72" width="36" height="28" rx="4" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="3"/><circle cx="152" cy="82" r="3" fill="#fff" fill-opacity=".35"/>'
    : '<path d="M152 74v32l26-16z" fill="#fff" fill-opacity=".3"/>'
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 180" preserveAspectRatio="xMidYMid slice">
    <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="${a}"/><stop offset="1" stop-color="${b}"/></linearGradient></defs>
    <rect width="320" height="180" fill="url(#g)"/>${sign}</svg>`
  return 'data:image/svg+xml,' + encodeURIComponent(svg).replace(/\(/g, '%28').replace(/\)/g, '%29').replace(/'/g, '%27')
}

// ---- the sample projects

const clip = (id: string, source: string, start: number, end: number, more: Partial<Clip> = {}): Clip => ({
  id, source, start, end, enabled: true, kind: 'keep', zoom: { start: 1, end: 1 }, focus_x: 0.5, focus_y: 0.5, volume: 0.25,
  fade_in: false, fade_out: false, transition: 'cut', transition_seconds: 0.5, punches: [], speed: 1, speed_to: null, hold: 0,
  steady: false, path: [], reverse: false, ...more,
})
const title = (id: string, kind: Title['kind'], text: string, more: Partial<Title> = {}): Title => ({
  id, kind, text, sub: null, clip: null, offset: 0, seconds: 3, position: 'middle', ...more,
})
const base = (more: Partial<Plan>): Plan => ({
  version: 1, width: 1080, height: 1920, fps: 30, show_captions: false, clips: [], captions: [], music: null, look: 'none',
  caption_size: 'medium', caption_position: 'bottom', planned_by: 'rules', notes: [], transitions: 'dynamic', beat_zooms: true,
  titles: [], title_style: 'bold', caption_style: 'line', clean_sound: false, duck: true, sound_effects: false, shake: false,
  lyrics: [], show_lyrics: false, lyric_style: 'elegant', lyric_color: 'mix', lyric_position: 'auto', lyric_reveal: 'word',
  letterbox: false, blackouts: [], intensity: 'off', glow: false, flashes: [], jolts: [], strobes: [], leaks: [], colour_from: null, ...more,
})

function goaPlan(): Plan {
  const z = { start: 1, end: 1.08 }
  const clips = [
    clip('c1', '01_beach.mp4', 3.2, 5.2, { fade_in: true, zoom: z, speed: 0.5, start: 3.2, end: 4.2 }),
    clip('c2', '02_market.mp4', 1.0, 3.6, { speed: 2, speed_to: 0.6, transition: 'whip', transition_seconds: 0.25 }),
    clip('c3', '03_boat.mp4', 4.0, 6.0, { zoom: z, punches: [0.5] }),
    clip('c4', '04_dinner.jpg', 0, 2, { volume: 0, zoom: { start: 1, end: 1.14 }, transition: 'dissolve', transition_seconds: 0.6 }),
    clip('c5', '05_fort.mp4', 2.0, 4.0, { steady: true }),
    clip('c6', '06_dance.mp4', 6.2, 7.4, { speed: 0.6, punches: [0.2], transition: 'zoom', transition_seconds: 0.35 }),
    clip('c7', '02_market.mp4', 6.0, 8.0, { zoom: z }),
    clip('c8', '07_temple.mp4', 1.4, 3.4, { transition: 'slide', transition_seconds: 0.35 }),
    clip('c9', '06_dance.mp4', 1.0, 3.6, { speed: 2, speed_to: 0.6, punches: [1.0] }),
    clip('c10', '03_boat.mp4', 9.0, 11.0, { zoom: z }),
    clip('c11', '08_sunset.mp4', 5.0, 6.0, { speed: 0.5, fade_out: true, hold: 1.5 }),
    clip('c12', '05_fort.mp4', 8.0, 10.0, { enabled: false }),
  ]
  return base({
    width: 1080, height: 1920, clips, look: 'vivid', title_style: 'elegant', sound_effects: true, transitions: 'dynamic',
    music: { source: 'music.mp3', start: 0.3, volume: 1, beats: Array.from({ length: 120 }, (_, i) => 0.3 + i * 0.5) },
    titles: [title('x1', 'opening', 'Goa 2026', { sub: 'A family trip' }), title('x2', 'ending', 'See you next summer', { seconds: 3.5 }),
      title('x3', 'text', 'Day 2', { clip: 'c5', offset: 0.3, seconds: 2.5, position: 'top' })],
    notes: ['From your request: a travel video, about 20 seconds, vivid look, strongest shot first.',
      'The strongest shot was moved to the start.', 'The 3 best moments are in slow motion.',
      '2 shots rush in and slow down onto the cut (speed ramps).', '1 hand-held shot was steadied.',
      '1 file(s) were left out because they are too dark, blurry or shaky.'],
  })
}

const SAID: [string, number][] = [
  ['Good morning everyone, welcome back to the channel.', 1.2], ['Today I want to show you my morning routine.', 4.6],
  ['Um, so first things first.', 8.4], ['I start every day with a big glass of water.', 10.2],
  ['Then I write down three small goals for the day.', 14.0], ['It takes two minutes and it changes everything.', 18.3],
  ['After that, coffee and a quick walk outside.', 22.8], ['Try it tomorrow and tell me how it goes.', 27.1],
  ['See you in the next one!', 31.0],
]

function vlogPlan(): Plan {
  const captions: Caption[] = []
  const clips: Clip[] = []
  let n = 1
  SAID.forEach(([text, start], i) => {
    const words = text.split(' ').map((w, j) => ({ text: w, start: +(start + j * 0.32).toFixed(2), end: +(start + j * 0.32 + 0.27).toFixed(2) }))
    captions.push({ id: `t${i + 1}`, source: '01_morning.mp4', words, highlight: i === 5 })
    const end = words[words.length - 1].end + 0.15
    const filler = text.startsWith('Um')
    if (filler) clips.push(clip(`c${n++}`, '01_morning.mp4', start - 0.1, start + 0.4, { kind: 'filler', enabled: false, volume: 1 }))
    clips.push(clip(`c${n++}`, '01_morning.mp4', filler ? start + 0.4 : start - 0.1, end, {
      volume: 1, zoom: i % 2 ? { start: 1.12, end: 1.12 } : { start: 1, end: 1 },
    }))
    const next = i + 1 < SAID.length ? SAID[i + 1][1] - 0.1 : end + 1
    if (next - end > 0.3) clips.push(clip(`c${n++}`, '01_morning.mp4', end, next, { kind: 'silence', enabled: false, volume: 1 }))
  })
  return base({
    width: 1080, height: 1920, clips, captions, show_captions: true, caption_size: 'large', caption_style: 'pop',
    transitions: 'none', beat_zooms: false, clean_sound: true, look: 'warm',
    music: { source: 'music.mp3', start: 0, volume: 0.35, beats: [] },
    titles: [title('x1', 'opening', 'My morning routine', { seconds: 2.5, position: 'top' })],
    notes: ['From your request: a vlog video, fast pace, pop-up captions, background noise taken out.',
      'The speaker was kept in frame, and zooms alternate between sentences.'],
  })
}

// Lines written for the demo (not from any real song), and where each starts in the song.
const SUNG: [string, number][] = [['Raat ki roshni mein', 0.4], ['Hum chalte rahe', 2.3], ['Sheher ki galiyon se', 4.4],
  ['Dil ki dhadkan tak', 6.6], ['Yeh lamha hamara', 8.8], ['Kabhi na ruke', 11.0]]

function lyricPlan(): Plan {
  const lyrics = SUNG.map(([text, start], i) => ({
    id: `l${i + 1}`, words: text.split(' ').map((w, j) => ({ text: w, start: +(start + j * 0.42).toFixed(2), end: +(start + j * 0.42 + 0.38).toFixed(2) })),
  }))
  const cuts = [...SUNG.map(([, s]) => Math.max(0, s - 0.4)), 13.4]
  const files = ['01_ride.mp4', '02_signal.mp4', '03_bridge.mp4', '04_friends.mp4', '05_lights.mp4', '06_home.mp4']
  const clips = files.map((f, i) => clip(`c${i + 1}`, f, 2, 2 + cuts[i + 1] - cuts[i], {
    volume: 0, zoom: i % 2 ? { start: 1, end: 1 } : { start: 1, end: 1.08 }, focus_x: [0.7, 0.3, 0.5, 0.72, 0.28, 0.5][i],
    fade_in: i === 0, fade_out: i === files.length - 1,
  }))
  return base({
    width: 1920, height: 1080, clips, look: 'cinematic', transitions: 'none', beat_zooms: false, title_style: 'elegant',
    music: { source: 'music.mp3', start: 0, volume: 1, beats: Array.from({ length: 40 }, (_, i) => i * 0.55) },
    lyrics, show_lyrics: true,
    notes: ['From your request: a lyric edit video, about 15 seconds, normal pace, cinematic look, straight cuts, the song\'s lyrics.',
      "The song's lyrics appear as they are sung, and the shots change with its lines."],
  })
}

type Version = { number: number; plan: Plan; label: string | null; created: string }
type Entry = { project: Project; versions: Version[]; exports: ExportFile[]; template: () => Plan }

const now = () => new Date().toISOString()
const copy = <T,>(x: T): T => JSON.parse(JSON.stringify(x))
// What a new video in the demo starts from. The demo itself starts with no projects: the list fills only with
// videos the visitor makes in the New video form.
const KINDS: Entry[] = [
  {
    project: {
      id: 'demo-vlog', name: 'Morning routine vlog', status: 'ready', stage: 'Ready', progress: 1, error: null, rendered: 1,
      footage: 34.5, source: '01_morning.mp4', reply: null, originals_deleted: 0,
      files: [{ file: '01_morning.mp4', name: 'morning.mp4', kind: 'video' }, { file: 'music.mp3', name: 'soft-piano.mp3', kind: 'music' }],
      options: { mode: 'talking', preset: 'vlog' },
    },
    versions: [{ number: 1, plan: vlogPlan(), label: 'First edit', created: now() }], exports: [], template: vlogPlan,
  },
  {
    project: {
      id: 'demo-goa', name: 'Goa trip 2026', status: 'ready', stage: 'Ready', progress: 1, error: null, rendered: 2,
      footage: 96.0, source: '01_beach.mp4', reply: null, originals_deleted: 0,
      files: [['01_beach.mp4', 'beach.mp4'], ['02_market.mp4', 'market.mp4'], ['03_boat.mp4', 'boat-ride.mp4'], ['04_dinner.jpg', 'dinner.jpg'],
        ['05_fort.mp4', 'aguada-fort.mp4'], ['06_dance.mp4', 'beach-party.mp4'], ['07_temple.mp4', 'temple.mp4'], ['08_sunset.mp4', 'sunset.mp4']]
        .map(([file, name]): ProjectFile => ({ file, name, kind: file.endsWith('.jpg') ? 'photo' : 'video' }))
        .concat([{ file: 'music.mp3', name: 'summer-vibes.mp3', kind: 'music' }]),
      options: { mode: 'montage', preset: 'travel' },
    },
    versions: [{ number: 1, plan: goaPlan(), label: 'First edit', created: now() },
      { number: 2, plan: goaPlan(), label: 'put shot 1 in slow motion; added whooshes', created: now() }],
    exports: [{ file: 'export-16-9-small.mp4', shape: '16:9', quality: 'small', bytes: 9_400_000 }], template: goaPlan,
  },
]
const LYRIC_KIND: Entry = {
  project: {
    id: 'demo-lyric', name: 'Night ride lyric edit', status: 'ready', stage: 'Ready', progress: 1, error: null, rendered: 1,
    footage: 64.0, source: '01_ride.mp4', reply: null, originals_deleted: 0,
    files: ['01_ride.mp4', '02_signal.mp4', '03_bridge.mp4', '04_friends.mp4', '05_lights.mp4', '06_home.mp4']
      .map((file): ProjectFile => ({ file, name: file.slice(3), kind: 'video' }))
      .concat([{ file: 'music.mp3', name: 'night-song.mp3', kind: 'music' }]),
    options: { mode: 'montage', preset: 'lyric' },
  },
  versions: [], exports: [], template: lyricPlan,
}
const store: Entry[] = []
let settings = { keep_days: 30 }
let made = 0

const find = (id: string) => {
  const e = store.find((x) => x.project.id === id)
  if (!e) throw new Error('This project is not in the demo any more.')
  return e
}
const wait = <T,>(x: T, ms = 160) => new Promise<T>((ok) => setTimeout(() => ok(copy(x)), ms))
const NOT_HERE = 'the website demo can’t edit videos. Download Cineva to have this done on your own computer in seconds'

/** A pretend render: the stages the real editor goes through, sped up. */
function pretend(e: Entry, stages: [string, number][], done: () => void) {
  const p = e.project
  p.status = 'working'
  p.error = null
  let i = 0
  const step = () => {
    if (p.status !== 'working') return
    if (i >= stages.length) { p.status = 'ready'; p.stage = 'Ready'; p.progress = 1; done(); return }
    ;[p.stage, p.progress] = stages[i++]
    setTimeout(step, 900)
  }
  step()
}
const MAKING: [string, number][] = [['Copying the files', 0.04], ['Looking at file 1 of 3', 0.15], ['Listening to the speech', 0.32],
  ['Finding the beat of the song', 0.45], ['Planning the edit', 0.53], ['Making the video', 0.68], ['Making the video', 0.86], ['Making the video', 0.97]]

function start(files: File[], o: Options): Promise<Project> {
  const montage = o.mode === 'montage'
  const sung = montage && (o.lyrics ?? o.preset === 'lyric')
  const from = sung ? LYRIC_KIND : KINDS.find((x) => x.project.id === (montage ? 'demo-goa' : 'demo-vlog'))!
  const id = `demo-new-${++made}`
  const name = o.title?.trim() || files[0]?.name.replace(/\.[^.]+$/, '') || 'New video'
  const plan = from.template()
  if (o.look) plan.look = o.look
  // The visitor's own titles and fonts, so the choices on the form show in the editor.
  const opening = plan.titles.find((t) => t.kind === 'opening')
  if (o.title?.trim() && opening) Object.assign(opening, { text: o.title.trim(), sub: o.subtitle?.trim() || null })
  if (o.title_style) plan.title_style = o.title_style
  plan.title_font = o.title_font ?? null
  plan.caption_font = o.caption_font ?? null
  plan.lyric_font = o.lyric_font ?? null
  if (o.letterbox ?? o.preset === 'cinematic') plan.letterbox = true
  if (montage && (o.energy_cuts ?? o.preset === 'cinematic')) plan.blackouts = [[6.2, 6.7]]
  if (sung && o.lyrics_text?.trim()) {  // the visitor's own lines, spread over the song
    const lines = o.lyrics_text.split('\n').map((l) => l.trim()).filter(Boolean).slice(0, 12)
    plan.lyrics = lines.map((text, i) => ({
      id: `l${i + 1}`, words: text.split(/\s+/).map((w, j) => ({ text: w, start: +(0.4 + i * 2.2 + j * 0.4).toFixed(2), end: +(0.4 + i * 2.2 + j * 0.4 + 0.36).toFixed(2) })),
    }))
  }
  const e: Entry = {
    project: { ...copy(from.project), id, name: files.length > 1 && !o.title ? `${name} + ${files.length - 1} more` : name, rendered: null,
      reply: null, options: copy(o), stage: 'Copying the files', progress: 0 },
    versions: [], exports: [], template: from.template,
  }
  store.unshift(e)
  pretend(e, MAKING, () => { e.versions = [{ number: 1, plan, label: 'First edit', created: now() }]; e.project.rendered = 1 })
  return wait(e.project, 500)
}

export const demoApi = {
  system: () => wait<System>({ ollama_running: true, model: 'qwen3:4b', model_ready: true, speech_ready: true, free_disk_gb: 212.4 }),
  projects: () => wait(store.map((e) => e.project), 60),
  presets: () => wait(PRESETS),
  create: (files: File[], o: Options) => start(files, o),
  createMontage: (files: File[], _music: File | undefined, o: Options) => start(files, o),
  async remove(id: string) { store.splice(store.indexOf(find(id)), 1) },
  retry(id: string) {
    const e = find(id)
    pretend(e, MAKING, () => { if (!e.versions.length) e.versions = [{ number: 1, plan: e.template(), label: 'First edit', created: now() }]; e.project.rendered = e.versions.length })
    return wait(e.project)
  },
  plan(id: string, number?: number): Promise<SavedPlan> {
    const e = find(id)
    const v = e.versions.find((x) => x.number === (number ?? e.project.rendered)) ?? e.versions[e.versions.length - 1]
    if (!v) return Promise.reject(new Error('This video is still being made.'))
    return wait({ number: v.number, plan: v.plan, history: e.versions.map(({ number, created, label }) => ({ number, created, label })) })
  },
  revise(id: string, request: string) {
    const e = find(id)
    e.project.reply = { request, done: [], not_done: [NOT_HERE], version: null }
    return wait(e.project, 600)
  },
  stop(id: string) {
    const e = find(id)
    e.project.status = e.project.rendered ? 'ready' : 'failed'
    e.project.error = e.project.rendered ? null : 'Stopped before the video was finished. Press Try again to start over.'
    return wait(e.project)
  },
  rename(id: string, name: string) { const e = find(id); e.project.name = name; return wait(e.project) },
  exports: (id: string) => wait(find(id).exports),
  exportVideo(id: string, shape: Shape, quality: Quality) {
    const e = find(id)
    pretend(e, [['Making the export', 0.3], ['Making the export', 0.8]], () => {
      e.exports.push({ file: `export-${shape.replace(':', '-')}-${quality}.mp4`, shape, quality, bytes: quality === 'small' ? 9_100_000 : quality === 'best' ? 64_000_000 : 31_000_000 })
    })
    return wait(e.project)
  },
  deleteOriginals(id: string) { const e = find(id); e.project.originals_deleted = 1; return wait(e.project) },
  settings: () => wait<Settings>({
    ...settings, choices: [0, 7, 30, 90], folder: 'C:\\Users\\you\\ai-video-editor\\projects',
    projects: Object.fromEntries(store.map((e, i) => [e.project.id, [412e6, 1.24e9, 380e6][i % 3]])),
    total: store.reduce((n, _, i) => n + [412e6, 1.24e9, 380e6][i % 3], 0),
  }),
  saveSettings(keep_days: number) { settings = { keep_days }; return demoApi.settings() },
  async removeAll() { store.splice(0, store.length) },
  async shutdown() { location.href = '../index.html' },
  savePlan(id: string, plan: Plan, backTo?: number) {
    const e = find(id)
    const number = e.versions.length + 1
    e.versions.push({ number, plan: copy(plan), label: backTo ? `Went back to version ${backTo}` : 'Your own changes', created: now() })
    pretend(e, [['Making the video', 0.4], ['Making the video', 0.9]], () => { e.project.rendered = number })
    e.project.reply = null
    return wait(e.project)
  },
}
