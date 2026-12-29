# Cineva

Two ways to edit, both automatic:

- **Talking video:** give it a video of someone talking, or several to join in order. It cuts the pauses, keeps the
  speaker in frame (following them if they move), adds zooms and captions, takes out background hiss and hum, and
  dissolves where one recording gives way to the next. Add a song if you like: it plays quietly under the voice and dips
  whenever someone speaks.
- **Montage:** give it videos and photos from a trip or an event, and a song if you like. It picks the best moments, leaves
  out dark, blurry and shaky footage, and cuts the shots on the beat of the song. It adds transitions between shots
  (smooth dissolves for calm edits; a lively mix of cuts, zooms, whips and slides for fast ones) and quick zooms on
  strong beats. Transitions are centred on the cuts, so the beat timing never shifts. It can slow the best moments down,
  give lively shots a speed ramp (rushing in, then slowing onto the cut), steady hand-held shots and add whooshes on
  moving transitions. A shot keeps its length in the video whatever its speed, so the cuts stay on the beat.

Pick what kind of video it is, and the editor makes the choices for you:

| Kind | What it does |
| --- | --- |
| Travel | Prefers steady, sharp scenery; slow motion, every shot steadied, smooth dissolves, vivid colour, best shot first |
| Vlog | Talking: fast pace, large pop-up captions, clean sound, dissolves between recordings. Montage: the clips' own sound, a lively mix |
| Birthday or party | Prefers faces; slow motion, warm colour, soft dissolves, zooms on the beat, the clips' sound kept |
| Promo or ad | 15 seconds, fast cuts, speed ramps, whooshes, bright colour, music only, strongest shots first and last |
| Highlights | Prefers moments with movement; slow motion, speed ramps, whooshes, cinematic colour, strongest shots first and last |

The form fills in its choices, and you can still change any of them. Writing "a promo for my cafe" or "birthday party
montage" picks the kind too, and "make it a travel video" changes a finished one.

Either kind can have titles: an opening title with a line under it, closing words (a shop's address, "thanks for
watching"), and text at any moment. Type them in the form, write them in a request in quotes (title "Goa 2026", end with
"Open daily, 8am to 10pm"), or add them later: "change the title to "Goa 2027"", "add the text "Day 2" at 0:12",
"make the titles elegant", or the **Titles and text** panel in the editor. Text stays with its shot when shots move.
Lettering comes in three styles (bold, elegant, thin), and each kind of video picks the one that suits it.

Captions come in three styles: the whole sentence with the spoken word lit up, pop-up captions a few big words at a
time (as on Reels and Shorts), or one word at a time.

For either one you can also describe what you want in your own words, such as "30 seconds, cinematic, start with the
best shot", "under a minute, fast, big captions at the top", "highlights with slow motion and whooshes" or "play it at
1.25x, pop captions, clean up the audio". The editor understands length, pace, shape, colour look, captions and their
style, zooms, transitions, slow motion, speed ramps, freeze frames, playing faster, steadying and sound, and tells you
plainly about anything it can't do yet.

You can also give it a video whose editing you like. It measures that video's pace, shape, colour, captions, fades and
whether it cuts on the beat, and edits yours the same way. Only the style is copied: none of the reference's footage
or music goes into your video. If you also write a request, your words win.

Once a video is made, ask for changes in plain words under the video: "shorten the intro", "replace the last shot",
"move shot 3 to the start", "cut the part where I say thanks for watching", "make the captions bigger", "music quieter",
"make shot 2 slow motion", "speed ramp on shot 4", "freeze the last frame", "add sound effects", "play it at 1.5x",
"make it 20 seconds" or "undo". Only the parts you name change; your own edits stay. The editor lists what it changed
and what it couldn't do, and every change is a new version you can go back from.

A finished video can also be exported in another shape (vertical, wide, square) or quality (best, or a small 720p file
for sharing). Anything being made can be stopped, and every version in the history says what it changed.

Everything runs on your own computer with free tools. No video is sent anywhere. Under **Storage and privacy** you can
have projects deleted automatically after 7, 30 or 90 days, see how much space each one uses, or delete them all. In a
project, **Delete originals** removes the editor's copies of your files and keeps only the finished video.

## Start

1. Install Python 3.13 and Node.js 22 if you don't have them.
2. Double-click `setup.bat` once. It downloads about 1 GB of free tools and models.
3. Double-click `start.bat`. The editor opens at http://127.0.0.1:8000. To stop it, press **Close the editor** at the
   bottom of the page, or close the black window.

## Where things are kept

This folder holds only the code. Everything large or private is in `ai-video-editor` in your user folder (`C:\Users\<you>\ai-video-editor`), because OneDrive often uploads the Desktop:

| Folder | What is in it |
| --- | --- |
| `projects` | Your uploaded videos, the finished edits and their exports. Also, per project: what was learnt from the files (`analysis.json`), small pictures (`thumbs`) and rendered pieces (`pieces`, so a change only re-renders the shots it touches) |
| `models` | The speech and face models |
| `test_media` | Videos for checking quality. `test_media/montage` holds made-up clips, photos and a song for montages |
| `evaluation` | Results of those checks |
| `venv`, `frontend`, `cache` | Installed tools. Safe to delete: `setup.bat` makes them again |

You can move this code folder anywhere.

## Optional: a local AI model

Without one, fixed rules plan the edit. With one, the model also scores every sentence, and the editor zooms in on the most important ones and highlights them in green. The first edit after starting the computer can take an extra minute or two while the model loads.

1. Install [Ollama](https://ollama.com/download).
2. Run `ollama pull qwen3:4b`. The editor finds it by itself.
3. To see what the model picks, run this in Command Prompt, in this folder: `"%USERPROFILE%\ai-video-editor\venv\Scripts\python" tools\try_model.py`.

To use another model, set the `EDITOR_OLLAMA_MODEL` environment variable to its name.

## How it works

| Step | File |
| --- | --- |
| Read the files: size, shots, loudness, faces, quality, shake, colour, the beat of a song | `backend/app/media.py` |
| Learn the style of a reference video | `backend/app/style.py` |
| Turn speech into timed words | `backend/app/speech.py` |
| Transitions between shots and zooms on the beat | `backend/app/ai/transitions.py` |
| Kinds of video (travel, vlog, birthday, promo, highlights) and how each judges a good moment | `backend/app/ai/presets.py` |
| Titles and text: reading them from requests, placing them on the timeline | `backend/app/ai/titles.py` |
| Slow motion, speed ramps, freeze frames, steadying, and the crop following a face | `backend/app/ai/speed.py` |
| Decide the edit, with rules or a local model. Montages: `ai/montage.py`. Written requests: `ai/request.py`. Change requests: `ai/revise.py` | `backend/app/ai/` |
| Keep the analysis of a project's files, for later changes | `backend/app/saved.py` |
| How long projects are kept, deleting originals, space used | `backend/app/privacy.py` |
| The edit plan format | `backend/app/schema.py` |
| Check the plan before using it | `backend/app/validate.py` |
| Make the video with FFmpeg | `backend/app/render.py` |
| Run the steps in order | `backend/app/pipeline.py` |
| Web server and storage | `backend/app/main.py`, `backend/app/db.py` |
| Web page | `frontend/src/` |

The AI never makes the video itself. It only helps write the plan, and the plan is checked before every render.

## Progress against the blueprint

- [x] Phase 0: setup
- [x] Phase 1: talking videos (still to do: check it on 10 to 20 real recordings)
- [x] Phase 2: several clips and photos, with music (still to do: check it on real trip and event footage)
- [x] Phase 3: editing from a written request
- [x] Phase 4: copying the style of a reference video (still to do: check it on real reels and films)
- [x] Phase 5: change requests in plain words
- [x] Phase 6: polish: stopping work, closing from the page, version labels, renaming, exports, privacy controls,
  faster changes (still to do: give it to a few testers)

## Beyond the blueprint

- [x] 7.1 Transitions and zooms on the beat
- [x] 7.2 Kinds of video (travel, vlog, birthday, promo, highlights), and several talking videos joined
- [x] 7.3 Titles and text
- [x] 7.4 Speed, sound, captions and framing: slow motion, speed ramps, freeze frames, playing faster, steadying,
  the crop following a face, pop-up and one-word captions, noise removal, music under a talking video that dips
  under speech, whooshes and beat thumps made by the editor itself (no sound files are downloaded)
- [x] 7.5 Viral reel edits: a "Viral reel" kind of video (best moment first as a hook, hard cuts on the beat,
  velocity ramps every few shots, camera shake on the beat, white flash and glitch transitions with their own
  sounds, one-word captions for talking reels), and vintage film, VHS tape and teal-and-orange looks. Ask for
  "a viral reel", "an Instagram edit", "flash transitions", "camera shake" or "a vintage look"
- [x] 7.6 Lyric edits: a "Lyric edit" kind of montage. The song's lyrics are heard by the speech model (or pasted,
  and then shown in the user's own spelling, such as Hinglish, and timed to the singing), shown word by word as they
  are sung in elegant lettering with a flowing capital, placed in the empty space beside the person, some lines
  stacked a word to a row or led by one big script word, white and pink in turn. A new shot comes with every line.
  Lyrics can be restyled, moved, recoloured and corrected in the editor's Text tab or by asking ("pink lyrics on
  the left", "no lyrics"). There is also a Neon night look
- [x] 7.7 Cinematic edits: a "Cinematic" kind of montage, cut like a music video. The song's loudness and hits are
  measured beat by beat: shots last about two seconds where it is calm and get quicker as it builds, its hardest hits
  break into bursts of very quick shots (a few frames each, from different clips), and the picture goes black for a
  moment just before the drop, which comes in on a new shot. Widescreen bars (a 2.39:1 strip, for any video) and a
  Teal night look. Ask for "a cinematic edit", "a music video", "black bars" or "quick bursts"
- [x] 7.8 Effects that follow the song (an "effects director", from how music videos and effects-heavy edits are
  made: map the song, hold back while it builds, release on the drop). Every montage with a song gets an intensity
  (Off, Subtle, Bold, Extreme; chosen from the pace or the kind of video): zoom punches on the song's hardest hits,
  camera jolts, a white flash and a jolt on the drop, black and white until the drop where the colour comes in, warm
  light leaks drifting across cuts in calm parts, and at Extreme a strobe flickering into the drop. The effects are
  placed again after every change, so they stay on the song. Also a soft Glow for any video, and any shot can play
  backwards ("play shot 3 backwards"). Ask for "extreme effects", "subtle effects", "no effects" or "dreamy glow"
- [x] 7.9 The part of the song: by default a montage now uses the song's strongest stretch (loudest for the video's
  whole length, starting where the song lifts, usually the chorus or the drop) instead of its intro. In the form, a
  waveform of the song lets you choose "Cineva chooses", "From the start" or drag a box to any part and listen to it
  first. Ask for "start the song at 1:05", "use the chorus" or "use the song from the beginning"; afterwards the
  editor's Sound tab has Earlier part, Later part, Best part, From the start and a start time
- [x] 7.10 Fonts, text anywhere, adjustments and shot effects. A library of 41 free fonts comes with Cineva (bold,
  clean, elegant, script, handwritten, fun, retro and Hindi), in backend/app/fonts with their licences. A font picker
  shows each in your own words, for titles, captions and lyrics, on the form and in the editor; "captions in Bangers"
  works as a request too. Each title or text has its own font, colour, size, tilt, style (shadow, outline, glow, neon,
  box) and way of coming on (fade, pop, rise, slide, typewriter, zoom, blur, bounce). "Move text" lets you drag
  titles, captions and lyrics anywhere on the picture. The Picture tab adds Adjust sliders (exposure, contrast,
  saturation, vibrance, warmth, tint, highlights, shadows, fade, sharpen, vignette, grain), and every shot can have
  its own effect (black and white, sepia, dreamy, RGB split, duotone, blur, pixelate, negative, mirror), be flipped,
  or be shown whole over a blurred copy of itself instead of cropped

## Known limits

- The speech model often leaves out "um" and "uh". One it doesn't write down can't be cut automatically.
- HDR phone videos may look pale. Turn HDR off in the phone's camera settings for now.
- Text is written words only: no logos or stickers. Words for a title must be in quotes in a request (or after
  "titled"), so the editor never mistakes them for instructions. Hindi in Devanagari needs one of the Hindi fonts
  (or Poppins or Teko); the other library fonts have Latin letters only.
- The preview of dragged text and of Adjust sliders is close but drawn by the browser; the updated video shows it
  exactly.
- Montages judge shots by picture quality only (sharpness, light, shake, faces). They don't yet know *what* is in a shot,
  so they can't tell a sunset from a car park. That needs a vision model in Ollama, which is a later step.
- Montages have no captions, and speech in the clips is not transcribed.
- Cinematic bursts pick the sharpest, most-moving moments of other clips, not close-ups by what they show (that needs
  a vision model). A song that stays equally loud has no drop, so it gets no black pause.
- Flashes and strobes can be hard on people sensitive to flashing light: Extreme effects strobe into the drop. Choose
  Bold or Subtle for videos shared widely. Videos made before 7.8 have no measured song, so their effects can't be
  placed (make them again). Only a shot of 6 seconds or less can play backwards.
- Lyrics heard from a song are less reliable than speech: the speech model hears singing over music only roughly, and
  writes Hindi in Devanagari. Pasting the lyrics gives exact words in your own spelling; the model then only times them.
  Lines can be corrected in the editor. The flowing capital uses French Script MT where Office installed it, else Gabriola.
- Slow motion is smoothest on footage filmed at 50 or 60 frames a second, which slows to half speed. Footage at 30 slows
  to 0.6 and blends neighbouring frames, which can look a little soft on fast movement. Proper in-between frames
  (optical flow) would make renders many times slower, so it is not used.
- A speed-ramped shot plays without its own sound (the song carries it), because sped-up and slowed sound warbles.
  Slow motion and ramps are for montages; a talking video can only play faster or slower as a whole.
- Steadying takes an extra pass over each shaky shot and crops in a little. Only shots that move noticeably are steadied,
  unless you ask for all of them.
- The crop follows the largest face, sampled twice a second and smoothed. It does not follow a face that turns away,
  or anything that isn't a face.
- Noise removal learns the steady background sound (hiss, hum, fans, traffic). It can't take out sudden noises, or
  other people talking.
- Pop-up captions are in capitals and don't add emoji: the caption renderer can't draw colour emoji.
- Written requests: fixed rules read clear words (lengths, "warm", "no captions"). The local model only adds a pace and
  a colour look from a mood or occasion ("a gym edit", "like an old movie"). Requests about what is *in* the shots
  ("start with the beach") can't be followed yet.
- Style copying measures shot length, shape, colour, captions (where and how big), fades and cutting on the beat. It
  does not copy fonts, transitions, zooms, speed changes or animated text. It was checked on test videos made by the
  editor itself; real reels with fancy captions may be read less well.
- A talking video only cuts at pauses, so a fast reference makes it change framing more often rather than cut faster.
- Shortening a talking video to a length relies on the local model to judge which sentences matter. Without it, only
  greetings and sign-offs are cut. A small model sometimes misjudges, so check what was cut: you can tick it back.
- Change requests understand parts by place ("the intro", "the ending", "shot 3", "the last shot", "the part at 0:12"),
  by words said in a talking video, and by file name. They can't pick a shot by what is in it ("the beach shot") yet.
- Talking videos can't be reordered by request, and a part can't be made longer than what was said. When several
  recordings are joined, a whole recording can be moved ("put interview.mp4 first").
- The kinds of video judge moments by faces, steadiness and movement, not by what is in them: "highlights" finds where
  something moves, not where a goal is scored. Travel, birthday, promo and highlights need a montage; a single talking
  video can only be a vlog.
- Swapping a shot, finding the strongest shot and changing the pace or a montage's length need the analysis kept with
  each project since phase 5. For older projects, make the video again.
- Changing the pace, or a montage's length, plans the edit again, so shots chosen by hand are chosen afresh (the colour,
  captions and music settings stay).
- Transitions: dissolve, fade through black, slide, wipe, zoom and whip. Spin, glitch, 3D and light-leak transitions are
  not available. Talking videos use plain cuts unless you ask for transitions. Style copying does not copy a
  reference's transitions yet: a calm reference gets dissolves, a quick one a lively mix.
- Rendering uses the processor. The graphics card's encoder was tried on this computer and was no faster, with
  bigger files. Colour looks add a few seconds to every render.
- Stopping takes effect between steps of the local AI model, so it can take a few seconds while the model is thinking.
- Exports are made from the current version and are removed when the video changes, because they would be out of date.
- The first montage with music after starting the editor takes about 15 seconds longer while the beat finder warms up.
- Montages use the order you give the files. Phone files are named by time, so the page sorts them by name to start with.

## Website

`site/` is Cineva's public web page: plain HTML and CSS, no build step. It is put online with Vercel: import this
repository, set **Root Directory** to `site` and **Framework Preset** to **Other**. Every push to `main` updates it. The
page only describes Cineva and links to the download; the editor itself still runs on your own computer.

## For developers

- Tests: `"%USERPROFILE%\ai-video-editor\venv\Scripts\python" -m pytest backend/tests` in Command Prompt
- Montage test material: `"%USERPROFILE%\ai-video-editor\venv\Scripts\python" tools\make_montage_samples.py`, then
  `tools\make_style_references.py` for reference videos with a known style
- Quality check: put 10 to 20 varied videos in `test_media`, run `evaluate.bat`, then fill in the 1 to 5 scores in `scores.csv`
- After changing the web page in `frontend/src`, run `setup.bat` again

## Licence

Cineva's own code is under the MIT licence: see `LICENSE`. The tools and models it downloads have their own licences, worth checking before selling it.

Faster-Whisper and YuNet (the face model) are MIT. Librosa (the beat finder) is ISC. The FFmpeg build used here includes GPL parts, which puts conditions on
giving out copies of the app. The blueprint suggested MediaPipe for faces, but its current version no longer includes a
face model, so this project uses OpenCV with YuNet.
