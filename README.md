# JP Transcript Generator

日語逐字稿生成器 — Chrome Extension + Local AI Server

Generate Japanese subtitles for any web video using local AI transcription. No cloud, no fees, full privacy.

## Quick Start (Windows)

1. **Double-click `setup.bat`** — installs Python dependencies, ffmpeg, and deno
2. **Double-click `start-server.bat`** — starts the local transcription server
3. **Load the Chrome extension:**
   - Open `chrome://extensions/`
   - Enable **Developer mode** (top right)
   - Click **Load unpacked** → select the `extension/` folder
   - Pin the extension to your toolbar

## Quick Start (macOS / Linux)

```bash
chmod +x setup.sh
./setup.sh
cd server && python3 main.py
```

Then load the extension in Chrome as above.

## Usage

1. Open a YouTube video (or any page with a `<video>` element)
2. Click the extension icon — server should show **Online**
3. Click **"Generate Japanese Subtitles"**
4. Wait for transcription (progress shown in popup)
5. Japanese subtitles appear on the video automatically

**Fallback:** If audio can't be downloaded, use **"Upload Audio File"** to upload manually.

## Requirements

| Dependency | Required | Install |
|-----------|----------|---------|
| Python 3.10+ | Yes | [python.org](https://www.python.org/downloads/) |
| ffmpeg | Yes | `winget install ffmpeg` or [ffmpeg.org](https://ffmpeg.org/download.html) |
| deno | For YouTube | `winget install DenoLand.Deno` |
| CUDA GPU | Optional | Speeds up transcription ~5x |

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `WHISPER_MODEL` | `tiny` | Model size: `tiny`, `small`, `medium`, `large-v3` |
| `WHISPER_DEVICE` | `cuda` | `cpu`, `cuda`, or `auto` |
| `WHISPER_COMPUTE_TYPE` | `int8_float16` | `int8`, `float16`, `int8_float16`, etc. |
| `FFMPEG_DIR` | auto-detect | Path to ffmpeg/ffprobe binaries |

## Architecture

```
Chrome Extension (Manifest V3)
  ├── popup.js       → UI, triggers transcription
  ├── background.js  → Service worker, polling, server communication
  └── content.js     → Mounts VTT subtitles on <video>

Local Python Server (FastAPI @ localhost:8000)
  ├── yt-dlp          → Downloads audio from URLs
  ├── pydub           → Segments long audio (10 min chunks)
  ├── faster-whisper  → Transcribes Japanese speech (offline)
  └── VTT generator   → Produces subtitle files
```

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/health` | Server health check |
| POST | `/transcribe` | Start transcription from URL |
| POST | `/transcribe/upload` | Upload audio file |
| GET | `/task/{id}` | Get task status/progress |
| GET | `/task/{id}/vtt` | Download VTT subtitle file |
| GET | `/tasks` | List recent tasks |

## Troubleshooting

- **Server Offline:** Make sure `start-server.bat` is running
- **yt-dlp error about JS runtime:** Install deno: `winget install DenoLand.Deno`
- **ffmpeg not found:** Run `winget install ffmpeg` and restart the server
- **Slow transcription:** Set `WHISPER_DEVICE=cuda` if you have an NVIDIA GPU
- **CUDA DLL errors:** Install [CUDA Toolkit](https://developer.nvidia.com/cuda-downloads) or run `pip install nvidia-cublas-cu12 nvidia-cudnn-cu12`
