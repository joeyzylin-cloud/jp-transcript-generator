"""FastAPI server entry point for Japanese Transcript Generator."""

import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, JSONResponse
from pydantic import BaseModel

from config import HOST, PORT, VTT_DIR
from audio_processor import download_audio, segment_audio, url_to_id, save_uploaded_audio
from transcriber import transcribe_audio, transcribe_segments, get_model
from post_processor import post_process
from vtt_generator import generate_vtt, save_vtt
from task_manager import (
    create_task, get_task, update_task, list_tasks,
    TaskStatus,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = FastAPI(title="JP Transcript Generator", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

executor = ThreadPoolExecutor(max_workers=2)


class TranscribeRequest(BaseModel):
    url: str


def _run_transcription(task_id: str, url: str):
    """Background transcription pipeline."""
    try:
        # Step 1: Download or locate uploaded audio
        update_task(task_id, status=TaskStatus.DOWNLOADING.value, progress=0.05)
        if url.startswith("upload://"):
            # For uploads, audio is already saved with task_id as stem
            from config import AUDIO_DIR
            audio_path = AUDIO_DIR / f"{task_id}.wav"
            if not audio_path.exists():
                raise FileNotFoundError(f"Uploaded audio not found: {audio_path}")
        else:
            audio_path = download_audio(url)

        # Step 2: Segment
        update_task(task_id, status=TaskStatus.SEGMENTING.value, progress=0.15)
        segments = segment_audio(audio_path)

        # Calculate time offsets using ffprobe (fast, no full file load)
        offsets = []
        if len(segments) == 1:
            offsets = [0.0]
        else:
            current_offset = 0.0
            for seg_path in segments:
                offsets.append(current_offset)
                try:
                    import subprocess
                    result = subprocess.run(
                        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
                         "-of", "default=noprint_wrappers=1:nokey=1", str(seg_path)],
                        capture_output=True, text=True, timeout=10,
                    )
                    current_offset += float(result.stdout.strip())
                except Exception:
                    # Fallback: assume 10 min per segment
                    current_offset += 600.0

        # Step 3: Transcribe
        update_task(
            task_id,
            status=TaskStatus.TRANSCRIBING.value,
            progress=0.2,
            segments_total=len(segments),
            segments_done=0,
        )

        def progress_cb(done, total):
            pct = 0.2 + 0.6 * (done / total)
            update_task(task_id, progress=pct, segments_done=done)

        transcript = transcribe_segments(segments, offsets, progress_callback=progress_cb)

        # Step 4: Post-process
        update_task(task_id, status=TaskStatus.POST_PROCESSING.value, progress=0.85)
        transcript = post_process(transcript)

        # Step 5: Generate VTT
        vtt_path = save_vtt(transcript, task_id)
        update_task(
            task_id,
            status=TaskStatus.COMPLETED.value,
            progress=1.0,
            vtt_path=str(vtt_path),
        )
        logger.info("Task %s completed: %s", task_id, vtt_path)

        # Clean up segment files
        for seg_path in segments:
            if seg_path != audio_path:
                seg_path.unlink(missing_ok=True)

    except Exception as e:
        logger.exception("Task %s failed", task_id)
        update_task(task_id, status=TaskStatus.FAILED.value, error=str(e))


@app.get("/health")
async def health():
    return {"status": "ok", "version": "1.0.0"}


@app.post("/transcribe")
async def transcribe(req: TranscribeRequest):
    """Start a transcription task for the given URL."""
    task_id = url_to_id(req.url)

    # Check if already completed
    existing = get_task(task_id)
    if existing and existing.status == TaskStatus.COMPLETED and existing.vtt_path:
        vtt_file = Path(existing.vtt_path)
        if vtt_file.exists():
            return {"task_id": task_id, "status": "completed", "cached": True}

    # Check if already running
    if existing and existing.status in (
        TaskStatus.DOWNLOADING, TaskStatus.SEGMENTING,
        TaskStatus.TRANSCRIBING, TaskStatus.POST_PROCESSING,
    ):
        return {"task_id": task_id, "status": existing.status.value, "message": "already running"}

    # Pre-check: can yt-dlp handle this URL?
    from audio_processor import check_ytdlp_support
    if not check_ytdlp_support(req.url):
        return JSONResponse(
            status_code=422,
            content={
                "task_id": task_id,
                "error": "yt-dlp_unsupported",
                "message": "This site is not supported by yt-dlp. Use browser audio capture or upload.",
            },
        )

    # Create and start task
    task = create_task(task_id, req.url)
    loop = asyncio.get_event_loop()
    loop.run_in_executor(executor, _run_transcription, task_id, req.url)

    return {"task_id": task_id, "status": "pending"}


@app.post("/transcribe/upload")
async def transcribe_upload(file: UploadFile = File(...)):
    """Upload an audio file for transcription (Strategy C)."""
    data = await file.read()
    if len(data) == 0:
        raise HTTPException(400, "Empty file")

    audio_path = save_uploaded_audio(data, file.filename or "upload.wav")
    task_id = audio_path.stem

    existing = get_task(task_id)
    if existing and existing.status == TaskStatus.COMPLETED and existing.vtt_path:
        vtt_file = Path(existing.vtt_path)
        if vtt_file.exists():
            return {"task_id": task_id, "status": "completed", "cached": True}

    task = create_task(task_id, f"upload://{file.filename}")
    loop = asyncio.get_event_loop()
    loop.run_in_executor(executor, _run_transcription, task_id, f"upload://{file.filename}")

    return {"task_id": task_id, "status": "pending"}


@app.get("/task/{task_id}")
async def task_status(task_id: str):
    """Get task status and progress."""
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")

    return {
        "task_id": task.id,
        "status": task.status.value,
        "progress": task.progress,
        "segments_total": task.segments_total,
        "segments_done": task.segments_done,
        "error": task.error,
    }


@app.get("/task/{task_id}/vtt")
async def task_vtt(task_id: str):
    """Download the VTT file for a completed task."""
    task = get_task(task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    if task.status != TaskStatus.COMPLETED:
        raise HTTPException(400, f"Task not completed (status: {task.status.value})")
    if not task.vtt_path:
        raise HTTPException(500, "VTT path missing")

    vtt_file = Path(task.vtt_path)
    if not vtt_file.exists():
        raise HTTPException(500, "VTT file not found")

    content = vtt_file.read_text(encoding="utf-8")
    return PlainTextResponse(content, media_type="text/vtt")


@app.get("/tasks")
async def tasks_list():
    """List recent tasks."""
    tasks = list_tasks()
    return [
        {
            "task_id": t.id,
            "url": t.url,
            "status": t.status.value,
            "progress": t.progress,
            "created_at": t.created_at,
        }
        for t in tasks
    ]


@app.on_event("startup")
async def startup():
    """Pre-load the Whisper model on startup."""
    logger.info("Pre-loading Whisper model...")
    loop = asyncio.get_event_loop()
    await loop.run_in_executor(executor, get_model)
    logger.info("Server ready.")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False)
