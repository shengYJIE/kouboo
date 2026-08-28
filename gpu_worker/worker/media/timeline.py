"""
Timeline calculation for sentence-based video rendering.

This module provides the single source of truth for timing in the rendering pipeline.
Each sentence's start/end times are calculated from audio durations, ensuring:
- Monotonically increasing timestamps
- No gaps or overlaps between sentences
- Total duration equals sum of sentence durations
"""

import logging
from dataclasses import dataclass
from typing import List

logger = logging.getLogger(__name__)


@dataclass
class TimelineEntry:
    """A single sentence's position in the timeline.

    Attributes:
        sentence_id: Unique identifier for the sentence
        start_ms: Start time in milliseconds (inclusive)
        end_ms: End time in milliseconds (exclusive)
        duration_ms: Duration in milliseconds (end_ms - start_ms)
    """
    sentence_id: str
    start_ms: int
    end_ms: int
    duration_ms: int

    def __post_init__(self):
        """Validate invariants."""
        assert self.duration_ms == self.end_ms - self.start_ms, \
            f"Duration mismatch: duration_ms={self.duration_ms}, " \
            f"but end-start={self.end_ms - self.start_ms}"
        assert self.duration_ms >= 0, \
            f"Negative duration: {self.duration_ms}"


def calculate_timeline(sentences: List) -> List[TimelineEntry]:
    """Calculate timeline from sentence audio durations.

    This is the single source of truth for renderer timing. All other timing
    information (captions, scenes, lip sync) must reference these boundaries.

    Args:
        sentences: List of SentenceAudio objects with sentence_id and duration_ms

    Returns:
        List of TimelineEntry objects with calculated start/end times

    Raises:
        ValueError: If input is invalid

    Properties guaranteed:
        - timeline[0].start_ms == 0
        - timeline[i].end_ms == timeline[i+1].start_ms for all i
        - timeline[-1].end_ms == sum(s.duration_ms for s in sentences)
        - timeline[i].duration_ms == sentences[i].duration_ms for all i
    """
    if not sentences:
        return []

    timeline = []
    current_time_ms = 0

    for sentence in sentences:
        duration_ms = sentence.duration_ms

        # Validate duration
        if duration_ms < 0:
            raise ValueError(
                f"Sentence {sentence.sentence_id} has negative duration: {duration_ms}ms"
            )

        # Create timeline entry
        entry = TimelineEntry(
            sentence_id=sentence.sentence_id,
            start_ms=current_time_ms,
            end_ms=current_time_ms + duration_ms,
            duration_ms=duration_ms
        )

        timeline.append(entry)
        current_time_ms += duration_ms

    # Log warning if total duration exceeds 10 minutes
    total_duration_ms = current_time_ms
    max_duration_ms = 10 * 60 * 1000  # 10 minutes

    if total_duration_ms > max_duration_ms:
        logger.warning(
            f"Timeline duration ({total_duration_ms}ms = {total_duration_ms/1000:.1f}s) "
            f"exceeds recommended maximum of {max_duration_ms}ms (10 minutes)"
        )

    # Validate timeline integrity
    _validate_timeline(timeline)

    return timeline


def _validate_timeline(timeline: List[TimelineEntry]) -> None:
    """Validate timeline integrity.

    Ensures:
    - First entry starts at 0
    - No gaps or overlaps between entries
    - Monotonically increasing timestamps

    Raises:
        AssertionError: If timeline violates any constraint
    """
    if not timeline:
        return

    # First entry must start at 0
    assert timeline[0].start_ms == 0, \
        f"Timeline must start at 0, got {timeline[0].start_ms}"

    # Check all entries
    for i, entry in enumerate(timeline):
        # Duration consistency
        assert entry.duration_ms == entry.end_ms - entry.start_ms, \
            f"Entry {i} ({entry.sentence_id}) has inconsistent duration"

        # Non-negative duration
        assert entry.duration_ms >= 0, \
            f"Entry {i} ({entry.sentence_id}) has negative duration"

        # Check continuity with next entry
        if i < len(timeline) - 1:
            next_entry = timeline[i + 1]

            # No gap: this end == next start
            assert entry.end_ms == next_entry.start_ms, \
                f"Gap between entry {i} and {i+1}: " \
                f"{entry.sentence_id} ends at {entry.end_ms}, " \
                f"{next_entry.sentence_id} starts at {next_entry.start_ms}"

            # Monotonic: this start <= next start (equality allowed for zero-duration entries)
            assert entry.start_ms <= next_entry.start_ms, \
                f"Non-monotonic timeline: entry {i} starts at {entry.start_ms}, " \
                f"entry {i+1} starts at {next_entry.start_ms}"


def get_sentence_at_time(timeline: List[TimelineEntry], time_ms: int) -> TimelineEntry | None:
    """Find which sentence is active at a given time.

    Args:
        timeline: Timeline entries
        time_ms: Time in milliseconds

    Returns:
        TimelineEntry if time falls within a sentence, None otherwise
    """
    for entry in timeline:
        if entry.start_ms <= time_ms < entry.end_ms:
            return entry
    return None


def get_total_duration(timeline: List[TimelineEntry]) -> int:
    """Get total duration of timeline in milliseconds.

    Args:
        timeline: Timeline entries

    Returns:
        Total duration in milliseconds (0 if empty)
    """
    if not timeline:
        return 0
    return timeline[-1].end_ms
