"""Time-based, lazy chunk contract for at most ten minutes of media."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Iterator

FPS = 25
MAX_DURATION_MS = 600_000
DEFAULT_CHUNK_MS = 60_000


@dataclass(frozen=True)
class Chunk:
    index: int
    start_ms: int
    end_ms: int
    start_frame: int
    end_frame: int

    @property
    def frame_count(self) -> int:
        return self.end_frame - self.start_frame


def iter_chunks(
    duration_ms: int,
    sentence_boundaries_ms: Iterable[int] = (),
    *,
    max_chunk_ms: int = DEFAULT_CHUNK_MS,
    fps: int = FPS,
) -> Iterator[Chunk]:
    if not 0 < duration_ms <= MAX_DURATION_MS:
        raise ValueError("duration must be positive and no more than 10 minutes")
    if max_chunk_ms <= 0 or fps <= 0:
        raise ValueError("max chunk and fps must be positive")
    total_frames = round(duration_ms * fps / 1000)
    if total_frames <= 0:
        raise ValueError("duration must contain at least one frame")
    if round(max_chunk_ms * fps / 1000) <= 0:
        raise ValueError("max chunk must contain at least one frame")
    boundaries = sorted({int(value) for value in sentence_boundaries_ms if 0 < value < duration_ms})
    start_ms = start_frame = index = 0
    while start_ms < duration_ms:
        limit = min(start_ms + max_chunk_ms, duration_ms)
        if limit < duration_ms and round(limit * fps / 1000) >= total_frames:
            limit = duration_ms
        candidates = [
            value
            for value in boundaries
            if start_ms < value <= limit
            and start_frame < round(value * fps / 1000) < total_frames
        ]
        end_ms = candidates[-1] if candidates else limit
        end_frame = round(end_ms * fps / 1000)
        if end_frame <= start_frame:
            raise ValueError("chunk must contain at least one frame")
        yield Chunk(index, start_ms, end_ms, start_frame, end_frame)
        start_ms, start_frame, index = end_ms, end_frame, index + 1
