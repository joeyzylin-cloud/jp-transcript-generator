"""Audio download and segmentation module."""

import hashlib
import os
import subprocess
import logging
from pathlib import Path
from typing import Optional

from pydub import AudioSegment
from pydub.silence import detect_silence

from config import (
    AUDIO_DIR,
    FFMPEG_DIR,
    YTDLP_FORMAT,
    SEGMENT_DURATION_MS,
    SILENCE_THRESH_DB,
    MIN_SILENCE_LEN_MS,
)

logger = logging.getLogger(__name__)

# Resolve ffmpeg/ffprobe paths
FFMPEG = os.path.join(FFMPEG_DIR, "ffmpeg.exe") if os.path.isdir(FFMPEG_DIR) else "ffmpeg"
FFPROBE = os.path.join(FFMPEG_DIR, "ffprobe.exe") if os.path.isdir(FFMPEG_DIR) else "ffprobe"

# Tell pydub where ffmpeg/ffprobe are
AudioSegment.converter = FFMPEG
AudioSegment.ffprobe = FFPROBE


def url_to_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def check_ytdlp_support(url: str) -> bool:
    """Quick check if yt-dlp can handle this URL (without downloading)."""
    try:
        result = subprocess.run(
            ["yt-dlp", "--simulate", "--no-download", "--no-playlist", url],
            capture_output=True, text=True, timeout=15,
        )
        return result.returncode == 0
    except Exception:
        return False


def download_audio(url: str) -> Path:
    """Download audio from URL using yt-dlp. Returns path to WAV file."""
    audio_id = url_to_id(url)
    output_path = AUDIO_DIR / f"{audio_id}.wav"

    if output_path.exists():
        logger.info("Audio already cached: %s", output_path)
        return output_path

    temp_path = AUDIO_DIR / f"{audio_id}_temp"

    cmd = [
        "yt-dlp",
        "--no-playlist",
        "-f", YTDLP_FORMAT,
        "-x",
        "--audio-format", "wav",
        "--audio-quality", "0",
        "-o", str(temp_path) + ".%(ext)s",
        url,
    ]

    # Only pass --ffmpeg-location if we have a specific directory
    if FFMPEG_DIR:
        cmd.insert(-1, "--ffmpeg-location")
        cmd.insert(-1, FFMPEG_DIR)

    logger.info("Downloading audio: %s", url)
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=600)

    if result.returncode != 0:
        raise RuntimeError(f"yt-dlp failed: {result.stderr}")

    # yt-dlp outputs with extension appended
    temp_wav = temp_path.with_suffix(".wav")
    if not temp_wav.exists():
        # May have downloaded in another format, convert with ffmpeg
        for f in AUDIO_DIR.glob(f"{audio_id}_temp.*"):
            subprocess.run(
                [FFMPEG, "-i", str(f), "-ar", "16000", "-ac", "1", str(output_path), "-y"],
                capture_output=True,
                timeout=300,
            )
            f.unlink()
            return output_path

    # Convert to 16kHz mono for Whisper
    subprocess.run(
        [FFMPEG, "-i", str(temp_wav), "-ar", "16000", "-ac", "1", str(output_path), "-y"],
        capture_output=True,
        timeout=300,
    )
    temp_wav.unlink(missing_ok=True)

    logger.info("Audio saved: %s", output_path)
    return output_path


def segment_audio(audio_path: Path) -> list[Path]:
    """Split audio into ~10-minute segments at silence boundaries."""
    stem = audio_path.stem

    # Check for existing segments
    existing = sorted(audio_path.parent.glob(f"{stem}_seg*.wav"))
    if existing:
        logger.info("Using %d cached segments for %s", len(existing), audio_path.name)
        return existing

    audio = AudioSegment.from_wav(str(audio_path))
    total_ms = len(audio)

    if total_ms <= SEGMENT_DURATION_MS:
        return [audio_path]

    # Detect silence points
    silences = detect_silence(
        audio,
        min_silence_len=MIN_SILENCE_LEN_MS,
        silence_thresh=SILENCE_THRESH_DB,
    )

    # Build split points near 10-minute boundaries
    split_points = [0]
    target = SEGMENT_DURATION_MS

    while target < total_ms:
        best_point: Optional[int] = None
        best_distance = float("inf")

        for start, end in silences:
            mid = (start + end) // 2
            distance = abs(mid - target)
            if distance < best_distance and mid > split_points[-1]:
                best_distance = distance
                best_point = mid

        if best_point and best_distance < SEGMENT_DURATION_MS * 0.3:
            split_points.append(best_point)
        else:
            split_points.append(target)

        target = split_points[-1] + SEGMENT_DURATION_MS

    split_points.append(total_ms)

    # Export segments
    stem = audio_path.stem
    segments = []
    for i in range(len(split_points) - 1):
        start_ms = split_points[i]
        end_ms = split_points[i + 1]
        segment = audio[start_ms:end_ms]
        seg_path = audio_path.parent / f"{stem}_seg{i:03d}.wav"
        segment.export(str(seg_path), format="wav")
        segments.append(seg_path)
        logger.info("Segment %d: %.1fs - %.1fs", i, start_ms / 1000, end_ms / 1000)

    return segments


def save_uploaded_audio(data: bytes, filename: str) -> Path:
    """Save user-uploaded audio file."""
    audio_id = hashlib.sha256(data).hexdigest()[:16]
    ext = Path(filename).suffix or ".wav"
    raw_path = AUDIO_DIR / f"{audio_id}_upload{ext}"
    raw_path.write_bytes(data)

    output_path = AUDIO_DIR / f"{audio_id}.wav"
    if not output_path.exists():
        subprocess.run(
            [FFMPEG, "-i", str(raw_path), "-ar", "16000", "-ac", "1", str(output_path), "-y"],
            capture_output=True,
            timeout=300,
        )

    return output_path
