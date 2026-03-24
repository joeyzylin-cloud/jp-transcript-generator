"""WebVTT subtitle file generator."""

from pathlib import Path
from transcriber import TranscriptSegment
from config import VTT_DIR
from audio_processor import url_to_id


def format_timestamp(seconds: float) -> str:
    """Convert seconds to VTT timestamp format HH:MM:SS.mmm"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = seconds % 60
    return f"{hours:02d}:{minutes:02d}:{secs:06.3f}"


def generate_vtt(segments: list[TranscriptSegment]) -> str:
    """Generate WebVTT content from transcript segments."""
    lines = ["WEBVTT", ""]

    for i, seg in enumerate(segments, 1):
        start = format_timestamp(seg.start)
        end = format_timestamp(seg.end)
        lines.append(str(i))
        lines.append(f"{start} --> {end}")
        lines.append(seg.text)
        lines.append("")

    return "\n".join(lines)


def save_vtt(segments: list[TranscriptSegment], task_id: str) -> Path:
    """Generate and save VTT file, returning its path."""
    content = generate_vtt(segments)
    vtt_path = VTT_DIR / f"{task_id}.vtt"
    vtt_path.write_text(content, encoding="utf-8")
    return vtt_path
