"""Whisper transcription core logic using faster-whisper."""

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from faster_whisper import WhisperModel

from config import WHISPER_MODEL, WHISPER_LANGUAGE, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE

logger = logging.getLogger(__name__)

_model: Optional[WhisperModel] = None


@dataclass
class TranscriptSegment:
    start: float  # seconds
    end: float
    text: str


def _test_transcribe(model: WhisperModel) -> bool:
    """Run a minimal transcription to verify CUDA actually works at runtime."""
    import tempfile, wave, struct
    # Create a tiny silent WAV file
    tmp_path = Path(tempfile.gettempdir()) / "whisper_cuda_test.wav"
    with wave.open(str(tmp_path), "w") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(struct.pack("<h", 0) * 16000)  # 1 second of silence
    try:
        segments, _ = model.transcribe(str(tmp_path), language="ja")
        list(segments)  # force iteration
        return True
    except Exception as e:
        logger.warning("Runtime transcription test failed: %s", e)
        return False
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass  # file may still be locked on Windows


def get_model() -> WhisperModel:
    global _model
    if _model is None:
        logger.info("Loading Whisper model: %s", WHISPER_MODEL)

        device = WHISPER_DEVICE
        compute_type = WHISPER_COMPUTE_TYPE

        # Try CUDA first, with a real transcription test
        if device in ("cuda", "auto"):
            try:
                candidate = WhisperModel(
                    WHISPER_MODEL,
                    device="cuda",
                    compute_type=compute_type,
                )
                logger.info("CUDA model loaded, running verification test...")
                if _test_transcribe(candidate):
                    _model = candidate
                    logger.info("Model loaded and verified on CUDA")
                    return _model
                else:
                    logger.warning("CUDA transcription test failed, falling back to CPU")
            except Exception as e:
                logger.warning("CUDA init failed: %s: %s", type(e).__name__, e)

            device = "cpu"
            compute_type = "int8"

        _model = WhisperModel(
            WHISPER_MODEL,
            device=device,
            compute_type=compute_type,
        )
        logger.info("Model loaded on %s (%s)", device, compute_type)
    return _model


def transcribe_audio(audio_path: Path, time_offset: float = 0.0) -> list[TranscriptSegment]:
    """Transcribe a single audio file and return segments with timestamps."""
    model = get_model()

    logger.info("Transcribing: %s (offset=%.1fs)", audio_path.name, time_offset)

    # initial_prompt biases Whisper toward correct kanji usage and punctuation style.
    # Providing example text with common kanji significantly improves character selection.
    initial_prompt = (
        "こんにちは。今日は天気がいいですね。"
        "私たちは日本語の勉強を始めましょう。"
        "彼女は東京大学の学生です。"
        "この問題について議論しましょう。"
        "経済的な影響を考慮する必要があります。"
        "技術の進歩は目覚ましいものがあります。"
        "それでは、よろしくお願いいたします。"
    )

    segments_iter, info = model.transcribe(
        str(audio_path),
        language=WHISPER_LANGUAGE,
        vad_filter=True,
        word_timestamps=True,
        beam_size=5,
        initial_prompt=initial_prompt,
    )

    results = []
    for seg in segments_iter:
        results.append(TranscriptSegment(
            start=seg.start + time_offset,
            end=seg.end + time_offset,
            text=seg.text.strip(),
        ))

    logger.info("Transcribed %d segments from %s", len(results), audio_path.name)
    return results


def transcribe_segments(
    segment_paths: list[Path],
    segment_offsets: list[float],
    progress_callback=None,
) -> list[TranscriptSegment]:
    """Transcribe multiple audio segments with time offsets."""
    all_results = []
    total = len(segment_paths)

    for i, (path, offset) in enumerate(zip(segment_paths, segment_offsets)):
        segs = transcribe_audio(path, time_offset=offset)
        all_results.extend(segs)

        if progress_callback:
            progress_callback(i + 1, total)

    all_results.sort(key=lambda s: s.start)
    return all_results
