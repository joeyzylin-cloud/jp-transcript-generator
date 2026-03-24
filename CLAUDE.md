# JP Transcript Generator

## Project Overview
Chrome Extension + Local Python Server for generating Japanese subtitles on web videos using local AI (faster-whisper). No cloud dependency.

## Architecture
- **Extension** (`extension/`): Manifest V3 Chrome Extension
  - `background.js` — Service worker: server communication, polling, fallback strategies (yt-dlp → browser capture → manual upload)
  - `popup.js` / `popup.html` — UI: trigger transcription, show progress
  - `content.js` — Injected into pages: mounts VTT subtitles on `<video>` elements, handles audio capture fallback
  - `manifest.json` — Permissions: activeTab, scripting, storage, alarms; host_permissions for localhost:8000

- **Server** (`server/`): FastAPI on localhost:8000
  - `main.py` — FastAPI entry point, CORS, endpoints
  - `transcriber.py` — Whisper model loading & transcription (initial_prompt for better kanji, beam_size=5)
  - `audio_processor.py` — yt-dlp download + pydub segmentation (10min chunks at silence points)
  - `vtt_generator.py` — Generates WebVTT from transcript segments
  - `post_processor.py` — Subtitle cleanup: split long lines, remove duplicates, clamp duration 1.5-7s
  - `task_manager.py` — SQLite task queue & state management
  - `config.py` — Auto-detects ffmpeg/deno/CUDA paths; model defaults: medium, CUDA, int8_float16

## Key Technical Details
- Whisper params: language="ja", model="medium", vad_filter=True, word_timestamps=True, beam_size=5, initial_prompt with Japanese text for better kanji selection
- Audio extraction: Strategy A (yt-dlp) → Strategy B (captureStream + accelerated playback) → Strategy C (manual upload)
- Service worker uses chrome.alarms for keep-alive (25s) and task polling (3s)
- Content script handles both direct `<video>` and iframe-embedded videos

## Current Status
- Core functionality working: YouTube transcription with VTT overlay
- Model upgraded from tiny to medium for better accuracy
- CUDA GPU acceleration enabled
- Need to improve support for non-YouTube sites (e.g., Bahamut Anime https://ani.gamer.com.tw/)

## Setup
```bash
pip install -r server/requirements.txt
python server/main.py  # starts on localhost:8000
# Load extension/ folder in chrome://extensions/ (Developer mode)
```

## Dependencies
Python: fastapi, uvicorn, faster-whisper, yt-dlp, pydub, python-multipart, audioop-lts
System: ffmpeg, deno (for yt-dlp YouTube JS extraction), CUDA toolkit (optional, for GPU)
