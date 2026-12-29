import { demoApi, demoArt } from './demo'

export type Options = {
  mode: 'talking' | 'montage'
  aspect: '9:16' | '16:9' | '1:1' | 'original'
  captions: boolean
  zooms: boolean
  remove_fillers: boolean
  pace: 'relaxed' | 'normal' | 'fast'
  language: string | null
  length: number
  keep_sound: boolean
  prompt: string | null
  transitions?: TransitionStyle
  beat_zooms?: boolean | null
  open_with_best?: boolean
  preset?: Preset
  look?: Look | null
  caption_size?: 'small' | 'medium' | 'large' | null
  caption_style?: CaptionStyle | null
  slow_motion?: boolean | null
  speed_ramps?: boolean | null
  steady?: boolean | null
  clean_sound?: boolean | null
  sound_effects?: boolean | null
  shake?: boolean | null
  lyrics?: boolean | null
  lyrics_text?: string | null
  lyric_style?: LyricStyle | null
  lyric_color?: LyricColor | null
  letterbox?: boolean | null
  energy_cuts?: boolean | null
  intensity?: Intensity | null
  glow?: boolean | null
  song_part?: 'best' | 'start' | null
  song_start?: number | null
  title?: string | null
  subtitle?: string | null
  end_text?: string | null
  title_style?: TitleStyle | null
  title_font?: string | null
  caption_font?: string | null
  lyric_font?: string | null
  reference_name?: string | null
}
export type CaptionStyle = 'line' | 'pop' | 'word'
export const CAPTION_STYLES: [CaptionStyle, string][] = [['line', 'Whole sentence'], ['pop', 'Pop-up, a few words'],
  ['word', 'One word at a time']]
export type TitleStyle = 'bold' | 'elegant' | 'minimal'
export const LETTERING: [TitleStyle, string][] = [['bold', 'Bold'], ['elegant', 'Elegant'], ['minimal', 'Thin and simple']]
export type TextAnimation = 'fade' | 'pop' | 'rise' | 'slide' | 'typewriter' | 'zoom' | 'blur' | 'bounce' | 'none'
export type TextEffect = 'auto' | 'shadow' | 'outline' | 'glow' | 'neon' | 'box' | 'none'
export type Title = {
  id: string; kind: 'opening' | 'ending' | 'text'; text: string; sub: string | null
  clip: string | null; offset: number; seconds: number; position: 'bottom' | 'middle' | 'top'
  font?: string | null; color?: string | null; size?: number; x?: number | null; y?: number | null; angle?: number
  animation?: TextAnimation; effect?: TextEffect
}
export const TEXT_ANIMATIONS: [TextAnimation, string][] = [['fade', 'Fade in'], ['pop', 'Pop'], ['rise', 'Rise up'],
  ['slide', 'Slide in'], ['typewriter', 'Typewriter'], ['zoom', 'Zoom in'], ['blur', 'Blur in'], ['bounce', 'Bounce'], ['none', 'None']]
export const TEXT_EFFECTS: [TextEffect, string][] = [['auto', 'Soft shadow'], ['outline', 'Outline'], ['shadow', 'Drop shadow'],
  ['glow', 'Glow'], ['neon', 'Neon'], ['box', 'Box'], ['none', 'Plain']]
export const SWATCHES = ['#ffffff', '#111111', '#ffd400', '#f5c86b', '#ff8a1f', '#ff3b3b', '#ff6ec8', '#a259ff', '#3fa9ff', '#2de2e6', '#3ddc84']
/** A font of Cineva's library: id, name, group, file; em is the browser's size for the renderer's, cap a capital's height. */
export type FontInfo = { id: string; name: string; group: string; file: string; em: number; cap: number; wide: number; hindi: boolean }
export const fontUrl = (f: FontInfo) => (DEMO ? `fonts/${f.file}` : `/api/fonts/${f.file}`)
export type ShotEffect = 'none' | 'black_and_white' | 'sepia' | 'rgb_split' | 'dreamy' | 'blur' | 'pixelate' | 'negative' | 'duotone' | 'mirror'
export const SHOT_EFFECTS: [ShotEffect, string][] = [['none', 'No effect'], ['black_and_white', 'Black and white'], ['sepia', 'Sepia'],
  ['dreamy', 'Dreamy'], ['rgb_split', 'RGB split'], ['duotone', 'Duotone'], ['blur', 'Blur'], ['pixelate', 'Pixelate'],
  ['negative', 'Negative'], ['mirror', 'Mirror']]
export type Fit = 'fill' | 'blur' | 'black'
export const FITS: [Fit, string][] = [['fill', 'Fill the frame'], ['blur', 'Whole, blurred behind'], ['black', 'Whole, black bars']]
export type Adjust = {
  exposure: number; contrast: number; saturation: number; vibrance: number; warmth: number; tint: number
  highlights: number; shadows: number; fade: number; sharpen: number; vignette: number; grain: number
}
export const NO_ADJUST: Adjust = { exposure: 0, contrast: 0, saturation: 0, vibrance: 0, warmth: 0, tint: 0, highlights: 0,
  shadows: 0, fade: 0, sharpen: 0, vignette: 0, grain: 0 }
/** The adjustment sliders: key, name, and whether they go below 0. */
export const ADJUSTMENTS: [keyof Adjust, string, boolean][] = [['exposure', 'Exposure', true], ['contrast', 'Contrast', true],
  ['saturation', 'Saturation', true], ['vibrance', 'Vibrance', true], ['warmth', 'Warmth', true], ['tint', 'Tint', true],
  ['highlights', 'Highlights', true], ['shadows', 'Shadows', true], ['fade', 'Fade', false], ['sharpen', 'Sharpen', false],
  ['vignette', 'Vignette', false], ['grain', 'Grain', false]]
export type Preset = 'none' | 'travel' | 'vlog' | 'birthday' | 'promo' | 'highlights' | 'viral' | 'lyric' | 'cinematic'
/** What a preset chooses for one kind of video. */
export type PresetChoices = Partial<Pick<Options, 'pace' | 'transitions' | 'look' | 'beat_zooms' | 'open_with_best' |
  'keep_sound' | 'length' | 'captions' | 'caption_size' | 'zooms' | 'remove_fillers' | 'caption_style' | 'slow_motion' |
  'speed_ramps' | 'steady' | 'clean_sound' | 'sound_effects' | 'shake' | 'lyrics' | 'letterbox' | 'energy_cuts' | 'intensity'>>
export type PresetInfo = {
  name: Preset; title: string; blurb: string; talking?: PresetChoices; montage?: PresetChoices
  lettering: TitleStyle; hints: { title?: string; subtitle?: string; end_text?: string }
}
export type Transition = 'cut' | 'dissolve' | 'fade_black' | 'slide' | 'wipe' | 'zoom' | 'whip' | 'flash' | 'glitch'
export type TransitionStyle = 'auto' | 'none' | 'between' | 'smooth' | 'dynamic' | 'fade_black' | 'slide' | 'zoom' | 'whip'
  | 'flash' | 'glitch' | 'viral'
export const TRANSITIONS: [TransitionStyle, string][] = [['none', 'Straight cuts'], ['smooth', 'Smooth dissolves'],
  ['dynamic', 'Lively mix'], ['between', 'Dissolves between files only'], ['fade_black', 'Fade through black'], ['slide', 'Slides'], ['zoom', 'Zooms'], ['whip', 'Whips'],
  ['viral', 'Viral: flashes and glitches on the beat'], ['flash', 'White flashes'], ['glitch', 'Glitches']]
export type Look = 'none' | 'warm' | 'cool' | 'cinematic' | 'bright' | 'moody' | 'black_and_white' | 'vivid' | 'film' | 'vhs' | 'teal_orange' | 'neon' | 'teal_night'
export const LOOKS: [Look, string][] = [['none', 'As filmed'], ['warm', 'Warm'], ['cool', 'Cool'], ['cinematic', 'Cinematic'],
  ['bright', 'Bright'], ['moody', 'Dark and moody'], ['black_and_white', 'Black and white'], ['vivid', 'Vivid'],
  ['film', 'Vintage film'], ['vhs', 'VHS tape'], ['teal_orange', 'Teal and orange'], ['neon', 'Neon night'], ['teal_night', 'Teal night']]
export type ProjectFile = { file: string; name: string; kind: 'video' | 'photo' | 'music' }
export type Project = {
  id: string; name: string; status: 'working' | 'ready' | 'failed'; stage: string
  progress: number; error: string | null; rendered: number | null; footage: number | null
  source: string; files: ProjectFile[] | null; reply: Reply | null; originals_deleted: number
  options?: Partial<Options>
}
export type Shape = 'same' | '9:16' | '16:9' | '1:1'
export type Quality = 'standard' | 'best' | 'small'
export type ExportFile = { file: string; shape: Shape; quality: Quality; bytes: number }
export type Settings = { keep_days: number; choices: number[]; projects: Record<string, number>; total: number; folder: string }
/** The editor's answer to the last change request. version is the plan it made, or null when nothing changed. */
export type Reply = { request: string; done: string[]; not_done: string[]; version: number | null; stopped?: boolean }
export type Clip = {
  id: string; source: string; start: number; end: number; enabled: boolean
  kind: 'keep' | 'silence' | 'filler'; zoom: { start: number; end: number }; focus_x: number; focus_y: number
  volume: number; fade_in: boolean; fade_out: boolean
  transition: Transition; transition_seconds: number; punches: number[]
  speed: number; speed_to: number | null; hold: number; steady: boolean; path: [number, number, number][]; reverse: boolean
  mirror?: boolean; effect?: ShotEffect; fit?: Fit
}
/** Seconds of footage a clip shows, as they last in the finished video, before any freeze. */
export const played = (c: Clip) => (c.end - c.start) / (c.speed_to ? (c.speed + c.speed_to) / 2 : c.speed)
/** How long a clip lasts in the finished video. */
export const seconds = (c: Clip) => played(c) + c.hold
export type Music = { source: string; start: number; volume: number; beats: number[]; energy?: number[]; hits?: number[] }
export type Word = { text: string; start: number; end: number }
export type Caption = { id: string; source: string; words: Word[]; highlight: boolean }
/** One sung line of the song; its times are seconds of the song. */
export type Lyric = { id: string; words: Word[] }
export type Intensity = 'off' | 'subtle' | 'bold' | 'extreme'
export const INTENSITIES: [Intensity, string][] = [['off', 'Off'], ['subtle', 'Subtle'], ['bold', 'Bold'], ['extreme', 'Extreme']]
export type LyricStyle = 'elegant' | 'bold' | 'minimal'
export type LyricColor = 'mix' | 'white' | 'pink' | 'gold' | 'blue'
export type LyricPosition = 'auto' | 'left' | 'right' | 'center' | 'bottom'
export const LYRIC_STYLES: [LyricStyle, string][] = [['elegant', 'Elegant'], ['bold', 'Bold'], ['minimal', 'Minimal']]
export const LYRIC_COLORS: [LyricColor, string, string][] = [['mix', 'White and pink', 'linear-gradient(135deg,#fff 50%,#ff6ec8 50%)'],
  ['white', 'White', '#fff'], ['pink', 'Pink', '#ff6ec8'], ['gold', 'Gold', '#f5c86b'], ['blue', 'Blue', '#7fd2ff']]
export const LYRIC_POSITIONS: [LyricPosition, string][] = [['auto', 'Beside the person'], ['left', 'Left'], ['right', 'Right'],
  ['center', 'Middle'], ['bottom', 'Bottom']]
export type Plan = {
  version: 1; width: number; height: number; fps: number; show_captions: boolean
  clips: Clip[]; captions: Caption[]; music: Music | null; look: Look
  caption_size: 'small' | 'medium' | 'large'; caption_position: 'bottom' | 'middle' | 'top'; planned_by: string; notes: string[]
  transitions: TransitionStyle; beat_zooms: boolean; titles: Title[]; title_style: TitleStyle
  caption_style: CaptionStyle; clean_sound: boolean; duck: boolean; sound_effects: boolean
  shake: boolean
  lyrics: Lyric[]; show_lyrics: boolean; lyric_style: LyricStyle; lyric_color: LyricColor
  lyric_position: LyricPosition; lyric_reveal: 'word' | 'line'
  letterbox: boolean; blackouts: [number, number][]; intensity: Intensity; glow: boolean
  flashes: number[]; jolts: number[]; strobes: [number, number][]; leaks: number[]; colour_from: number | null
  title_font?: string | null; caption_font?: string | null; caption_color?: string | null; caption_highlight?: string | null
  caption_x?: number | null; caption_y?: number | null; lyric_font?: string | null; lyric_x?: number | null; lyric_y?: number | null
  adjust?: Adjust
}
export type SavedPlan = { number: number; plan: Plan; history: { number: number; created: string; label: string | null }[] }
export type System = {
  ollama_running: boolean; model: string; model_ready: boolean; speech_ready: boolean; free_disk_gb: number
}

const json = (method: string, body: unknown): RequestInit =>
  ({ method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })

/** File sizes as people say them. */
export const size = (bytes: number) =>
  bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.max(1, Math.round(bytes / 1e3))} KB`

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response
  try {
    r = await fetch('/api' + path, init)
  } catch {
    throw new Error('The editor is not running. Start it again with start.bat.')
  }
  if (!r.ok) {
    const body = await r.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : `The editor refused this (error ${r.status}).`)
  }
  return r.status === 204 ? (undefined as T) : r.json()
}

const real = {
  system: () => call<System>('/system'),
  projects: () => call<Project[]>('/projects'),
  presets: () => call<PresetInfo[]>('/presets'),
  /** One talking video, or several joined in this order. */
  create(files: File[], options: Options, reference?: File, music?: File) {
    const body = new FormData()
    if (files.length === 1) body.append('file', files[0])
    else for (const f of files) body.append('files', f)
    if (reference) body.append('reference', reference)
    if (music) body.append('music', music)
    body.append('options', JSON.stringify(options))
    return call<Project>('/projects', { method: 'POST', body })
  },
  createMontage(files: File[], music: File | undefined, options: Options, reference?: File) {
    const body = new FormData()
    if (reference) body.append('reference', reference)
    for (const f of files) body.append('files', f)
    if (music) body.append('music', music)
    body.append('options', JSON.stringify(options))
    return call<Project>('/projects', { method: 'POST', body })
  },
  remove: (id: string) => call<void>(`/projects/${id}`, { method: 'DELETE' }),
  retry: (id: string) => call<Project>(`/projects/${id}/retry`, { method: 'POST' }),
  plan: (id: string, number?: number) => call<SavedPlan>(`/projects/${id}/plan${number ? `?number=${number}` : ''}`),
  revise: (id: string, request: string) =>
    call<Project>(`/projects/${id}/revise`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ request }),
    }),
  stop: (id: string) => call<Project>(`/projects/${id}/stop`, { method: 'POST' }),
  rename: (id: string, name: string) => call<Project>(`/projects/${id}`, json('PATCH', { name })),
  exports: (id: string) => call<ExportFile[]>(`/projects/${id}/exports`),
  exportVideo: (id: string, shape: Shape, quality: Quality) => call<Project>(`/projects/${id}/exports`, json('POST', { shape, quality })),
  deleteOriginals: (id: string) => call<Project>(`/projects/${id}/delete-originals`, { method: 'POST' }),
  settings: () => call<Settings>('/settings'),
  saveSettings: (keep_days: number) => call<Settings>('/settings', json('PUT', { keep_days })),
  removeAll: () => call<void>('/projects?confirm=all', { method: 'DELETE' }),
  shutdown: () => call<unknown>('/shutdown', { method: 'POST' }),
  savePlan: (id: string, plan: Plan, backTo?: number) =>
    call<Project>(`/projects/${id}/plan${backTo ? `?back_to=${backTo}` : ''}`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(plan),
    }),
}

/** True in the website demo, which shows the screens with sample projects and makes nothing. */
export const DEMO = import.meta.env.VITE_DEMO === '1'
export const api: typeof real = DEMO ? (demoApi as unknown as typeof real) : real

/** Where pictures, videos and downloads come from. */
export const media = {
  thumb: (id: string, file: string, t: number) =>
    DEMO ? demoArt(file, t) : `/api/projects/${id}/thumb/${encodeURIComponent(file)}?t=${t.toFixed(1)}`,
  result: (id: string, v: number | null) => `/api/projects/${id}/result.video?v=${v}`,
  original: (id: string, file: string, several: boolean) =>
    several ? `/api/projects/${id}/files/${encodeURIComponent(file)}` : `/api/projects/${id}/source.video`,
  // In the demo, "download" leads to installing Cineva, which is how anyone gets a real video.
  download: (id: string) => (DEMO ? '../index.html#install' : `/api/projects/${id}/result.video?download=true`),
  exported: (id: string, file: string) => (DEMO ? '../index.html#install' : `/api/projects/${id}/exports/${file}`),
}
