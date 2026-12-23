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
  reference_name?: string | null
}
export type Transition = 'cut' | 'dissolve' | 'fade_black' | 'slide' | 'wipe' | 'zoom' | 'whip'
export type TransitionStyle = 'auto' | 'none' | 'smooth' | 'dynamic' | 'fade_black' | 'slide' | 'zoom' | 'whip'
export const TRANSITIONS: [TransitionStyle, string][] = [['none', 'Straight cuts'], ['smooth', 'Smooth dissolves'],
  ['dynamic', 'Lively mix'], ['fade_black', 'Fade through black'], ['slide', 'Slides'], ['zoom', 'Zooms'], ['whip', 'Whips']]
export type Look = 'none' | 'warm' | 'cool' | 'cinematic' | 'bright' | 'moody' | 'black_and_white' | 'vivid'
export const LOOKS: [Look, string][] = [['none', 'As filmed'], ['warm', 'Warm'], ['cool', 'Cool'], ['cinematic', 'Cinematic'],
  ['bright', 'Bright'], ['moody', 'Dark and moody'], ['black_and_white', 'Black and white'], ['vivid', 'Vivid']]
export type ProjectFile = { file: string; name: string; kind: 'video' | 'photo' | 'music' }
export type Project = {
  id: string; name: string; status: 'working' | 'ready' | 'failed'; stage: string
  progress: number; error: string | null; rendered: number | null; footage: number | null
  source: string; files: ProjectFile[] | null; reply: Reply | null; originals_deleted: number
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
}
export type Music = { source: string; start: number; volume: number; beats: number[] }
export type Word = { text: string; start: number; end: number }
export type Caption = { id: string; source: string; words: Word[]; highlight: boolean }
export type Plan = {
  version: 1; width: number; height: number; fps: number; show_captions: boolean
  clips: Clip[]; captions: Caption[]; music: Music | null; look: Look
  caption_size: 'small' | 'medium' | 'large'; caption_position: 'bottom' | 'middle' | 'top'; planned_by: string; notes: string[]
  transitions: TransitionStyle; beat_zooms: boolean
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

export const api = {
  system: () => call<System>('/system'),
  projects: () => call<Project[]>('/projects'),
  create(file: File, options: Options, reference?: File) {
    const body = new FormData()
    body.append('file', file)
    if (reference) body.append('reference', reference)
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
