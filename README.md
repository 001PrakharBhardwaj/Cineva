# Cineva

**Phase 1 in progress:** Cineva is currently focused on talking-head video editing. Give it a video of someone talking. It cuts the pauses, keeps the speaker in frame, adds zooms and captions, and gives back a finished video.
Everything runs on your own computer with free tools. No video is sent anywhere.

## Start

1. Install Python 3.13 and Node.js 22 if you don't have them.
2. Double-click `setup.bat` once. It downloads about 1 GB of free tools and models.
3. Double-click `start.bat`. The editor opens at http://127.0.0.1:8000. Close the black window to stop it.

## Where things are kept

This folder holds only the code. Everything large or private is in `ai-video-editor` in your user folder (`C:\Users\<you>\ai-video-editor`), because OneDrive often uploads the Desktop:

| Folder | What is in it |
| --- | --- |
| `projects` | Your uploaded videos and the finished edits |
| `models` | The speech and face models |
| `test_media` | Videos for checking quality |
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
| Read the video: size, shots, loudness, faces, quality | `backend/app/media.py` |
| Turn speech into timed words | `backend/app/speech.py` |
| Decide the edit, with rules or a local model | `backend/app/ai/` |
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
- [ ] Phase 2: several clips and photos, with music
- [ ] Phase 3: editing from a written request
- [ ] Phase 4: copying the style of a reference video
- [ ] Phase 5: change requests in plain words
- [ ] Phase 6: polish

## Known limits

- The speech model often leaves out "um" and "uh". One it doesn't write down can't be cut automatically.
- HDR phone videos may look pale. Turn HDR off in the phone's camera settings for now.
- Captions use Arial. Other scripts rely on the fonts Windows has installed.

## For developers

- Tests: `"%USERPROFILE%\ai-video-editor\venv\Scripts\python" -m pytest backend/tests` in Command Prompt
- Quality check: put 10 to 20 varied videos in `test_media`, run `evaluate.bat`, then fill in the 1 to 5 scores in `scores.csv`
- After changing the web page in `frontend/src`, run `setup.bat` again

## Licences to check before selling it

Faster-Whisper and YuNet (the face model) are MIT. The FFmpeg build used here includes GPL parts, which puts conditions on
giving out copies of the app. The blueprint suggested MediaPipe for faces, but its current version no longer includes a
face model, so this project uses OpenCV with YuNet.
