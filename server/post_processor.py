"""Subtitle post-processing: sentence splitting, deduplication, timing fixes."""

import re
from typing import Optional

from transcriber import TranscriptSegment
from config import MIN_SUBTITLE_DURATION, MAX_SUBTITLE_DURATION

# Japanese punctuation for sentence splitting
JP_PUNCTUATION = re.compile(r"([。！？、．！？]+)")


def split_long_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Split segments that are too long based on Japanese punctuation."""
    result = []

    for seg in segments:
        duration = seg.end - seg.start

        if duration <= MAX_SUBTITLE_DURATION or len(seg.text) <= 20:
            result.append(seg)
            continue

        # Split by punctuation
        parts = JP_PUNCTUATION.split(seg.text)
        # Re-attach punctuation to preceding text
        merged_parts = []
        for p in parts:
            if JP_PUNCTUATION.match(p) and merged_parts:
                merged_parts[-1] += p
            elif p.strip():
                merged_parts.append(p)

        if len(merged_parts) <= 1:
            result.append(seg)
            continue

        # Distribute time proportionally by character count
        total_chars = sum(len(p) for p in merged_parts)
        current_time = seg.start

        for part in merged_parts:
            ratio = len(part) / total_chars if total_chars > 0 else 1 / len(merged_parts)
            part_duration = duration * ratio
            part_end = current_time + part_duration

            result.append(TranscriptSegment(
                start=current_time,
                end=part_end,
                text=part.strip(),
            ))
            current_time = part_end

    return result


def remove_duplicates(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Remove consecutive duplicate or near-duplicate segments."""
    if not segments:
        return segments

    result = [segments[0]]

    for seg in segments[1:]:
        prev = result[-1]
        # Skip if same text and overlapping/adjacent time
        if seg.text == prev.text and seg.start < prev.end + 1.0:
            # Extend previous segment end if needed
            prev.end = max(prev.end, seg.end)
            continue
        result.append(seg)

    return result


def clamp_durations(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Ensure each subtitle is within min/max duration constraints."""
    for seg in segments:
        duration = seg.end - seg.start

        if duration < MIN_SUBTITLE_DURATION:
            seg.end = seg.start + MIN_SUBTITLE_DURATION

        if duration > MAX_SUBTITLE_DURATION:
            seg.end = seg.start + MAX_SUBTITLE_DURATION

    return segments


def remove_empty(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Remove segments with empty or whitespace-only text."""
    return [s for s in segments if s.text.strip()]


def post_process(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Apply all post-processing steps in order."""
    segments = remove_empty(segments)
    segments = remove_duplicates(segments)
    segments = split_long_segments(segments)
    segments = clamp_durations(segments)
    return segments
