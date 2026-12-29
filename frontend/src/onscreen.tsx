/** What is written on the picture at a moment, as the browser can draw it: titles, captions and lyrics, sized and
 *  placed as the renderer will (render.py), so each can be dragged to where the user wants it. */
import type { ReactNode } from 'react'
import type { Caption, Clip, Plan, Title } from './api'
import { family, fontOf, textCss, type Placed } from './text'

type Span = { id: string; start: number; end: number; clip: Clip }
// Classic lettering of titles: the browser's fonts, how wide a letter is, and size compared with the bold style.
const CLASSIC: Record<string, [string, number, number]> = {
  bold: ['"Arial Black", "Arial Bold", Arial, sans-serif', 0.72, 1.0],
  elegant: ['Georgia, serif', 0.55, 1.0],
  minimal: ['"Segoe UI Light", "Segoe UI", "Helvetica Neue", sans-serif', 0.6, 0.9],
}
const CLASSIC_EM = 0.9 // the browser's size for the renderer's, for the classic fonts
const LYRIC_FONT: Record<string, string> = { elegant: 'Georgia, serif', bold: '"Arial Black", Arial, sans-serif', minimal: '"Segoe UI Light", sans-serif' }
const LYRIC_RGB: Record<string, string> = { mix: '#fff', white: '#fff', pink: '#ff6ec8', gold: '#f5c86b', blue: '#7fd2ff' }

/** When each title shows, as titles.shown() works it out. */
export function titleTimes(plan: Plan, parts: Span[]): [Title, number, number][] {
  const total = parts.length ? parts[parts.length - 1].end : 0
  const starts = Object.fromEntries(parts.map((s) => [s.id, s.start]))
  const out: [Title, number, number][] = []
  for (const t of plan.titles) {
    const s = t.kind === 'opening' ? 0 : t.kind === 'ending' ? Math.max(0, total - t.seconds)
      : t.clip && t.clip in starts ? starts[t.clip] + t.offset : null
    if (s == null) continue
    const e = Math.min(total, s + t.seconds)
    if (e - s >= 0.3) out.push([t, s, e])
  }
  return out
}

/** The caption being said at this moment of the finished video, and which of its words. */
export function captionAt(plan: Plan, parts: Span[], now: number): { cap: Caption; word: number } | null {
  const span = parts.find((s) => s.start <= now && now < s.end)
  const c = span?.clip
  if (!c || !span) return null
  const at = Math.min(c.end, c.start + (now - span.start) * c.speed)
  const cap = plan.captions.find((x) => x.source === c.source && x.words[0].start - 0.05 <= at && at <= x.words[x.words.length - 1].end + 0.3)
  return cap ? { cap, word: Math.max(0, cap.words.reduce((last, w, k) => (w.start <= at ? k : last), 0)) } : null
}

const px = (plan: Plan, size: number) => `${(size / plan.width) * 100}cqw`

/** Text on the picture at `now`. With `all`, captions and lyrics are shown even between their words (to place them). */
export function onScreen(plan: Plan, parts: Span[], now: number, setPlan: (p: Plan) => void, all: boolean): Placed[] {
  const W = plan.width, H = plan.height, short = Math.min(W, H), tall = H > W
  const items: Placed[] = []
  for (const [t, s, e] of titleTimes(plan, parts)) {
    if (!(s <= now && now < e)) continue
    const lib = fontOf(t.font ?? plan.title_font)
    const [classic, wide0, scale] = CLASSIC[plan.title_style]
    const grow = lib ? 0.62 / lib.cap : 1
    const wide = lib ? lib.wide * grow : wide0
    const want = short * (tall ? 0.13 : 0.11) * (lib ? 1 : scale) * (t.kind === 'text' ? 0.6 : 1) * (t.size ?? 1)
    const fit = (letters: number) => (0.88 * W) / (Math.max(letters, 1) * wide)
    const two = fit(t.text.length) < 0.8 * want && t.text.includes(' ')
    const letters = two ? Math.ceil(t.text.length / 2) + 1 : t.text.length
    const size = Math.max(short * (t.kind !== 'text' ? 0.06 : 0.045) * Math.min(1, t.size ?? 1), Math.min(want, fit(letters)))
    const css = size * (lib ? grow * lib.em : CLASSIC_EM)
    const thin = !lib && plan.title_style === 'minimal'
    const y = t.y ?? { top: tall ? 0.2 : 0.17, middle: 0.5, bottom: tall ? 0.7 : 0.8 }[t.position]
    items.push({
      key: 'title-' + t.id, x: t.x ?? 0.5, y, angle: t.angle ?? 0, className: 'placed-title',
      label: t.kind === 'opening' ? 'Title' : t.kind === 'ending' ? 'Closing words' : 'Text',
      style: {
        fontFamily: lib ? family(lib.id, 'sans-serif') : classic, fontSize: px(plan, css), width: 'max-content', maxWidth: '90cqw',
        fontWeight: !lib && plan.title_style === 'bold' ? 900 : lib ? 400 : 400, fontStyle: !lib && plan.title_style === 'elegant' ? 'italic' : undefined,
        letterSpacing: thin ? '0.1em' : undefined, ...textCss(t, thin),
      },
      node: <><span className="pl-main">{t.text}</span>{t.sub && <small>{t.sub}</small>}</>,
      move: (x, y) => setPlan({ ...plan, titles: plan.titles.map((o) => (o.id === t.id ? { ...o, x, y } : o)) }),
    })
  }
  if (plan.show_captions && plan.captions.length) {
    const hit = captionAt(plan, parts, now) ?? (all ? { cap: plan.captions[0], word: 0 } : null)
    if (hit) {
      const lib = fontOf(plan.caption_font)
      const base = short * (tall ? 0.085 : 0.065) * { small: 0.75, medium: 1, large: 1.3 }[plan.caption_size]
      const size = base * (plan.caption_style === 'word' ? 1.45 : plan.caption_style === 'pop' ? 1.2 : 1)
      const css = size * (lib ? (0.62 / lib.cap) * lib.em : CLASSIC_EM)
      const words = hit.cap.words.map((w) => w.text)
      const from = plan.caption_style === 'pop' ? Math.floor(hit.word / 3) * 3 : plan.caption_style === 'word' ? hit.word : 0
      const shown = plan.caption_style === 'line' ? words : words.slice(from, plan.caption_style === 'pop' ? from + 3 : hit.word + 1)
      const lit = hit.cap.highlight ? '#7aff66' : plan.caption_highlight ?? '#ffd24d'
      const y = plan.caption_y ?? { bottom: tall ? 0.72 : 0.88, middle: 0.5, top: tall ? 0.18 : 0.1 }[plan.caption_position]
      items.push({
        key: 'captions', x: plan.caption_x ?? 0.5, y, label: 'Captions', className: 'placed-caption',
        style: {
          fontFamily: lib ? family(lib.id, 'sans-serif') : 'Arial, sans-serif', fontWeight: lib ? 400 : 800, fontSize: px(plan, css),
          width: '86cqw', color: plan.caption_color ?? '#fff',
        },
        node: shown.map((w, k): ReactNode => (
          <span key={k} style={from + k === hit.word ? { color: lit } : undefined}>{plan.caption_style === 'line' ? w : w.toUpperCase()} </span>
        )),
        move: (x, y) => setPlan({ ...plan, caption_x: x, caption_y: y }),
      })
    }
  }
  if (plan.show_lyrics && plan.music && plan.lyrics.length) {
    const t = now + plan.music.start
    const total = parts.length ? parts[parts.length - 1].end : 0
    let i = plan.lyrics.findIndex((l, k) => {
      const next = plan.lyrics[k + 1]
      return l.words[0].start - 0.12 <= t && t < Math.min(l.words[l.words.length - 1].end + 0.9, next ? next.words[0].start - 0.15 : Infinity)
    })
    if (i < 0 && all) i = plan.lyrics.findIndex((l) => l.words[0].start >= plan.music!.start && l.words[0].start < plan.music!.start + total)
    if (i >= 0) {
      const line = plan.lyrics[i]
      const lib = fontOf(plan.lyric_font)
      const base = short * (tall ? 0.09 : 0.1)
      const css = base * (lib ? (0.62 / lib.cap) * lib.em : CLASSIC_EM)
      const side = plan.lyric_position === 'auto' ? 'center' : plan.lyric_position
      const [dx, dy] = { left: [0.27, 0.47], right: [0.73, 0.47], center: [0.5, tall ? 0.58 : 0.6], bottom: [0.5, tall ? 0.78 : 0.88] }[side]
      const colours = plan.lyric_color === 'mix' ? ['#fff', '#ff6ec8'] : [LYRIC_RGB[plan.lyric_color]]
      items.push({
        key: 'lyrics', x: plan.lyric_x ?? dx, y: plan.lyric_y ?? dy, label: 'Lyrics', className: 'placed-lyric',
        style: {
          fontFamily: lib ? family(lib.id, 'serif') : LYRIC_FONT[plan.lyric_style], fontSize: px(plan, css),
          fontWeight: !lib && plan.lyric_style === 'bold' ? 900 : 400, color: colours[i % colours.length], width: 'max-content', maxWidth: '84cqw',
        },
        node: line.words.map((w, k) => (
          <span key={k} className={all || plan.lyric_reveal === 'line' || w.start <= t ? 'on' : 'off'}>
            {!lib && plan.lyric_style === 'bold' ? w.text.toUpperCase() : w.text}{' '}
          </span>
        )),
        move: (x, y) => setPlan({ ...plan, lyric_x: x, lyric_y: y }),
      })
    }
  }
  return items
}
