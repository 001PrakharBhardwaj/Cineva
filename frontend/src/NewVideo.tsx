import { useState } from 'react'
import { api, type Options, type Project } from './api'

const LANGUAGES = [['', 'Detect automatically'], ['en', 'English'], ['hi', 'Hindi'], ['bn', 'Bengali'], ['ta', 'Tamil'],
  ['te', 'Telugu'], ['mr', 'Marathi'], ['ur', 'Urdu'], ['es', 'Spanish'], ['fr', 'French'], ['de', 'German'],
  ['pt', 'Portuguese'], ['ar', 'Arabic'], ['ja', 'Japanese']]

export function NewVideo({ created }: { created: (p: Project) => void }) {
  const [file, setFile] = useState<File>()
  const [over, setOver] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [o, setO] = useState<Options>({
    aspect: '9:16', captions: true, zooms: true, remove_fillers: true, pace: 'normal', language: null,
  })

  async function start(e: React.FormEvent) {
    e.preventDefault()
    if (!file) return
    setSending(true)
    setError('')
    try {
      created(await api.create(file, o))
    } catch (e) {
      setError((e as Error).message)
      setSending(false)
    }
  }

  const check = (key: 'captions' | 'zooms' | 'remove_fillers', label: string) => (
    <label className="check">
      <input type="checkbox" checked={o[key]} onChange={(e) => setO({ ...o, [key]: e.target.checked })} /> {label}
    </label>
  )

  return (
    <form className="new" onSubmit={start}>
      <h2>Edit a talking video</h2>
      <p className="lead">Choose a video of one person speaking. The editor cuts the pauses, frames the speaker and adds captions.</p>
      <label
        className={'drop' + (over ? ' over' : '')}
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]) }}
      >
        <input type="file" accept="video/*,.mkv" onChange={(e) => e.target.files?.[0] && setFile(e.target.files[0])} />
        <strong>{file ? file.name : 'Drop a video here, or click to choose'}</strong>
        <span>{file ? `${(file.size / 1e6).toFixed(1)} MB. Click to choose another.` : 'Your video stays on this computer.'}</span>
      </label>
      <div className="fields">
        <label>Shape
          <select value={o.aspect} onChange={(e) => setO({ ...o, aspect: e.target.value as Options['aspect'] })}>
            <option value="9:16">Vertical 9:16 (Reels, Shorts)</option>
            <option value="16:9">Wide 16:9 (YouTube)</option>
            <option value="1:1">Square 1:1</option>
            <option value="original">Same as the original</option>
          </select>
        </label>
        <label>Pace
          <select value={o.pace} onChange={(e) => setO({ ...o, pace: e.target.value as Options['pace'] })}>
            <option value="relaxed">Relaxed: cut long pauses only</option>
            <option value="normal">Normal</option>
            <option value="fast">Fast: cut almost every pause</option>
          </select>
        </label>
        <label>Spoken language
          <select value={o.language ?? ''} onChange={(e) => setO({ ...o, language: e.target.value || null })}>
            {LANGUAGES.map(([v, name]) => <option key={v} value={v}>{name}</option>)}
          </select>
        </label>
      </div>
      <div className="checks">
        {check('captions', 'Add captions')}
        {check('zooms', 'Add zooms')}
        {check('remove_fillers', 'Cut “um” and “uh”')}
      </div>
      {error && <p className="error" role="alert">{error}</p>}
      <button className="primary big" disabled={!file || sending}>{sending ? 'Copying the video…' : 'Auto edit'}</button>
    </form>
  )
}
