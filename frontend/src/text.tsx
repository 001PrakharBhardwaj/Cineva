/** Lettering: the font library and its picker, colours, the look of one text, and text placed by dragging it. */
import { useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { fontUrl, SWATCHES, TEXT_ANIMATIONS, TEXT_EFFECTS, type FontInfo, type Title } from './api'
import LIST from './fonts.json'
import { Icon } from './ui'

export const FONTS = LIST as FontInfo[]
const BY_ID = Object.fromEntries(FONTS.map((f) => [f.id, f]))
export const fontOf = (id: string | null | undefined): FontInfo | undefined => (id ? BY_ID[id] : undefined)
const GROUPS = [...new Set(FONTS.map((f) => f.group))]
const loaded = new Map<string, Promise<void>>()

/** The browser's name for a library font, loaded the first time it is needed. */
export function useFont(id: string | null | undefined): string | undefined {
  const f = fontOf(id)
  const [, ready] = useState(0)
  useEffect(() => { if (f) load(f).then(() => ready((n) => n + 1)) }, [f])
  return f ? `"cineva-${f.id}"` : undefined
}

function load(f: FontInfo): Promise<void> {
  let p = loaded.get(f.id)
  if (!p) {
    const face = new FontFace(`cineva-${f.id}`, `url(${fontUrl(f)})`)
    p = face.load().then((x) => { document.fonts.add(x) }, () => {})
    loaded.set(f.id, p)
  }
  return p
}

/** The browser's font-family for text in a library font, or for classic lettering. */
export const family = (id: string | null | undefined, classic: string) => (fontOf(id) ? `"cineva-${id}", ${classic}` : classic)

/** Choose a font from the library: each shown in its own letters, with the user's words as the sample. */
export function FontPicker({ value, onChange, sample, none = 'Cineva’s lettering', label = 'Font' }: {
  value: string | null | undefined; onChange: (id: string | null) => void; sample?: string; none?: string; label?: string
}) {
  const [open, setOpen] = useState(false)
  const [group, setGroup] = useState('All')
  const [find, setFind] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const current = fontOf(value)
  useFont(value)
  useEffect(() => {
    if (!open) return
    FONTS.forEach(load)
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false) }
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', esc)
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc) }
  }, [open])
  const shown = useMemo(() => FONTS.filter((f) => (group === 'All' || f.group === group) && f.name.toLowerCase().includes(find.toLowerCase())),
    [group, find])
  const words = (sample || '').trim().slice(0, 22) || 'Night Rides'
  return (
    <div className="font-picker" ref={box}>
      <button type="button" className="font-current" aria-haspopup="listbox" aria-expanded={open} aria-label={`${label}: ${current?.name ?? none}`}
        onClick={() => setOpen(!open)}>
        <span style={{ fontFamily: current ? `"cineva-${current.id}"` : undefined }}>{current?.name ?? none}</span>
        <Icon name="down" size={14} />
      </button>
      {open && (
        <div className="font-pop" role="dialog" aria-label="Choose a font">
          <input className="font-find" placeholder={`Search ${FONTS.length} fonts`} value={find} autoFocus onChange={(e) => setFind(e.target.value)} />
          <div className="chips small font-groups">
            {['All', ...GROUPS].map((g) => (
              <button key={g} type="button" className={'chip' + (g === group ? ' on' : '')} onClick={() => setGroup(g)}>{g}</button>
            ))}
          </div>
          <div className="font-grid" role="listbox" aria-label={label}>
            {group === 'All' && !find && (
              <button type="button" role="option" aria-selected={!current} className={'font-card' + (!current ? ' on' : '')}
                onClick={() => { onChange(null); setOpen(false) }}>
                <span className="font-sample classic">{words}</span><small>{none}</small>
              </button>
            )}
            {shown.map((f) => (
              <button key={f.id} type="button" role="option" aria-selected={f.id === value} className={'font-card' + (f.id === value ? ' on' : '')}
                onClick={() => { onChange(f.id); setOpen(false) }}>
                <span className="font-sample" style={{ fontFamily: `"cineva-${f.id}"`, fontSize: `${Math.min(2.1, 0.62 / f.cap * f.em * 1.6)}rem` }}>
                  {f.hindi && f.group === 'Hindi' ? 'रात की रोशनी' : words}
                </span>
                <small>{f.name}</small>
              </button>
            ))}
            {shown.length === 0 && <p className="hint">No font is called that.</p>}
          </div>
        </div>
      )}
    </div>
  )
}

/** A colour: the common ones as swatches, or any other. */
export function ColourPicker({ value, onChange, label, none }: {
  value: string | null | undefined; onChange: (v: string | null) => void; label: string; none?: string
}) {
  return (
    <div className="swatches" role="radiogroup" aria-label={label}>
      {none && (
        <button type="button" role="radio" aria-checked={!value} className="swatch none" title={none} aria-label={none} onClick={() => onChange(null)} />
      )}
      {SWATCHES.map((c) => (
        <button key={c} type="button" role="radio" aria-checked={value === c} className="swatch" style={{ background: c }}
          aria-label={c} title={c} onClick={() => onChange(c)} />
      ))}
      <label className="swatch any" title="Any colour">
        <input type="color" value={value ?? '#ffffff'} aria-label={`${label}: any colour`} onChange={(e) => onChange(e.target.value)} />
      </label>
    </div>
  )
}

/** How one text looks and comes on: font, colour, size, tilt, style and animation. */
export function TextLook({ title, change, sample }: { title: Title; change: (c: Partial<Title>) => void; sample: string }) {
  const placed = title.x != null || title.y != null
  return (
    <div className="text-look">
      <div className="row"><span className="field-label">Font</span>
        <FontPicker value={title.font} onChange={(font) => change({ font })} sample={sample} none="Same as the titles" /></div>
      <div className="row"><span className="field-label">Colour</span>
        <ColourPicker value={title.color} onChange={(color) => change({ color })} label="Text colour" none="White" /></div>
      <label className="row slider"><span className="field-label">Size</span>
        <input type="range" min={0.4} max={2.5} step={0.05} value={title.size ?? 1} onChange={(e) => change({ size: Number(e.target.value) })} />
        <output>{Math.round((title.size ?? 1) * 100)}%</output></label>
      <label className="row slider"><span className="field-label">Tilt</span>
        <input type="range" min={-30} max={30} step={1} value={title.angle ?? 0} onChange={(e) => change({ angle: Number(e.target.value) })} />
        <output>{title.angle ?? 0}°</output></label>
      <div className="row two">
        <label><span className="field-label">Style</span>
          <select value={title.effect ?? 'auto'} onChange={(e) => change({ effect: e.target.value as Title['effect'] })}>
            {TEXT_EFFECTS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
          </select></label>
        <label><span className="field-label">Comes on</span>
          <select value={title.animation ?? 'fade'} onChange={(e) => change({ animation: e.target.value as Title['animation'] })}>
            {TEXT_ANIMATIONS.map(([v, n]) => <option key={v} value={v}>{n}</option>)}
          </select></label>
      </div>
      <p className="hint place-hint">
        <Icon name="sliders" size={14} /> {placed ? 'Placed by hand.' : 'Drag it on the video to place it anywhere.'}
        {placed && <button type="button" className="link" onClick={() => change({ x: null, y: null })}>Put it back</button>}
      </p>
    </div>
  )
}

/** Something written on the picture that can be dragged: where it is (fractions of the picture), and how it looks. */
export type Placed = {
  key: string; x: number; y: number; angle?: number; label: string; node: ReactNode; style?: CSSProperties; className?: string
  move?: (x: number, y: number) => void
}

/** Text over the picture, in the picture's own proportions, that can be dragged anywhere on it. */
export function TextLayer({ items, ratio, editing, className = '' }: { items: Placed[]; ratio: number; editing: boolean; className?: string }) {
  const layer = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<string | null>(null)
  // The library fonts the text is in, loaded so the preview shows the real letters.
  const [, ready] = useState(0)
  const used = [...new Set(items.flatMap((it) => String(it.style?.fontFamily ?? '').match(/cineva-([a-z0-9_]+)/g) ?? []))].join(' ')
  useEffect(() => {
    const fonts = used.split(' ').filter(Boolean).map((x) => fontOf(x.slice(7))).filter((f): f is FontInfo => !!f)
    if (fonts.length) Promise.all(fonts.map(load)).then(() => ready((n) => n + 1))
  }, [used])
  function start(e: React.PointerEvent, it: Placed) {
    if (!editing || !it.move) return
    e.preventDefault()
    const el = e.currentTarget as HTMLElement
    el.setPointerCapture(e.pointerId)
    setDrag(it.key)
    const r = layer.current!.getBoundingClientRect()
    const grab = { dx: e.clientX - (r.left + it.x * r.width), dy: e.clientY - (r.top + it.y * r.height) }
    const clamp = (v: number) => Math.min(0.97, Math.max(0.03, v))
    const at = (ev: PointerEvent) => [clamp((ev.clientX - grab.dx - r.left) / r.width), clamp((ev.clientY - grab.dy - r.top) / r.height)] as const
    const moving = (ev: PointerEvent) => {
      const [x, y] = at(ev)
      // Close to the middle, it settles there: the middle is where text most often belongs.
      it.move!(Math.abs(x - 0.5) < 0.015 ? 0.5 : x, Math.abs(y - 0.5) < 0.015 ? 0.5 : y)
    }
    const done = () => { setDrag(null); el.removeEventListener('pointermove', moving); el.removeEventListener('pointerup', done); el.removeEventListener('pointercancel', done) }
    el.addEventListener('pointermove', moving)
    el.addEventListener('pointerup', done)
    el.addEventListener('pointercancel', done)
  }
  function nudge(e: React.KeyboardEvent, it: Placed) {
    if (!editing || !it.move) return
    const step = e.shiftKey ? 0.05 : 0.01
    const d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key]
    if (!d) return
    e.preventDefault()
    it.move(Math.min(0.97, Math.max(0.03, it.x + d[0])), Math.min(0.97, Math.max(0.03, it.y + d[1])))
  }
  return (
    <div ref={layer} className={'text-layer' + (editing ? ' editing' : '') + (className ? ' ' + className : '')} style={{ aspectRatio: String(ratio) }}>
      {editing && drag && <><span className="guide v" /><span className="guide h" /></>}
      {items.map((it) => (
        <div key={it.key} className={'placed' + (it.className ? ' ' + it.className : '') + (drag === it.key ? ' dragging' : '') + (it.move ? '' : ' fixed')}
          style={{ left: `${it.x * 100}%`, top: `${it.y * 100}%`, transform: `translate(-50%, -50%) rotate(${it.angle ?? 0}deg)`, ...it.style }}
          tabIndex={editing && it.move ? 0 : -1} role={editing && it.move ? 'button' : undefined}
          aria-label={editing && it.move ? `${it.label}: drag, or use the arrow keys, to move it` : undefined}
          onPointerDown={(e) => start(e, it)} onKeyDown={(e) => nudge(e, it)}>
          {editing && it.move && <span className="placed-tag">{it.label}</span>}
          {it.node}
        </div>
      ))}
    </div>
  )
}

/** A text's colour and edge as the browser draws them, close to how the video will. */
export function textCss(t: Pick<Title, 'color' | 'effect'>, classicThin = false): CSSProperties {
  const c = t.color ?? '#ffffff'
  const effect = t.effect ?? 'auto'
  const shadow = {
    auto: classicThin ? '0 0 6px rgba(0,0,0,.7)' : '0 0 2px #000, 0 2px 8px rgba(0,0,0,.8)',
    shadow: '0.06em 0.08em 0.06em rgba(0,0,0,.7)',
    outline: '-1.5px -1.5px 0 #000, 1.5px -1.5px 0 #000, -1.5px 1.5px 0 #000, 1.5px 1.5px 0 #000, 0 0 3px #000',
    glow: `0 0 0.12em ${c}, 0 0 0.35em ${c}aa`,
    neon: `0 0 0.06em #fff, 0 0 0.18em ${c}, 0 0 0.45em ${c}, 0 0 0.8em ${c}aa`,
    box: 'none', none: 'none',
  }[effect]
  return {
    color: effect === 'neon' ? '#fff' : c, textShadow: shadow,
    ...(effect === 'box' ? { background: 'rgba(0,0,0,.66)', padding: '0.12em 0.35em', borderRadius: 2 } : {}),
  }
}
