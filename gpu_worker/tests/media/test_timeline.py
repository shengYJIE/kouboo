"""
Timeline calculation tests.

Requirements from implementation plan:
1. Use real audio durations to calculate start/end, ensure monotonic and no gaps
2. 1000 random sentence length property tests to verify timeline doesn't drift
3. Sentence boundaries are the single source of truth for renderer timing
"""

import pytest
import random
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class SentenceAudio:
    """Represents audio for a single sentence."""
    sentence_id: str
    duration_ms: int  # milliseconds
    audio_path: Optional[str] = None


class TestTimelineContract:
    """Contract tests for timeline calculation."""

    def test_empty_timeline(self):
        """Empty sentence list produces empty timeline."""
        from worker.media.timeline import calculate_timeline

        timeline = calculate_timeline([])
        assert timeline == []

    def test_single_sentence(self):
        """Single sentence starts at 0."""
        from worker.media.timeline import calculate_timeline, TimelineEntry

        sentences = [SentenceAudio(sentence_id="s1", duration_ms=2000)]
        timeline = calculate_timeline(sentences)

        assert len(timeline) == 1
        assert timeline[0].sentence_id == "s1"
        assert timeline[0].start_ms == 0
        assert timeline[0].end_ms == 2000
        assert timeline[0].duration_ms == 2000

    def test_multiple_sentences_monotonic(self):
        """Multiple sentences have monotonically increasing timestamps."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=1500),
            SentenceAudio(sentence_id="s2", duration_ms=2000),
            SentenceAudio(sentence_id="s3", duration_ms=1000),
        ]
        timeline = calculate_timeline(sentences)

        assert len(timeline) == 3

        # Check monotonicity
        for i in range(len(timeline) - 1):
            assert timeline[i].end_ms == timeline[i + 1].start_ms, \
                f"Gap between sentence {i} and {i+1}"
            assert timeline[i].start_ms < timeline[i + 1].start_ms, \
                "Start times must be strictly increasing"

    def test_no_gaps_no_overlaps(self):
        """Timeline has no gaps or overlaps between sentences."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id=f"s{i}", duration_ms=random.randint(500, 3000))
            for i in range(10)
        ]
        timeline = calculate_timeline(sentences)

        # Verify continuous coverage from 0 to total duration
        assert timeline[0].start_ms == 0

        for i in range(len(timeline) - 1):
            # No gap: end of current == start of next
            assert timeline[i].end_ms == timeline[i + 1].start_ms
            # No overlap: end <= next start
            assert timeline[i].end_ms <= timeline[i + 1].start_ms

    def test_total_duration_matches_sum(self):
        """Total timeline duration equals sum of all sentence durations."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=1234),
            SentenceAudio(sentence_id="s2", duration_ms=5678),
            SentenceAudio(sentence_id="s3", duration_ms=910),
        ]
        timeline = calculate_timeline(sentences)

        expected_total = sum(s.duration_ms for s in sentences)
        actual_total = timeline[-1].end_ms

        assert actual_total == expected_total

    def test_sentence_id_preserved(self):
        """Sentence IDs are preserved in timeline entries."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="alpha", duration_ms=1000),
            SentenceAudio(sentence_id="beta", duration_ms=2000),
            SentenceAudio(sentence_id="gamma", duration_ms=1500),
        ]
        timeline = calculate_timeline(sentences)

        assert [entry.sentence_id for entry in timeline] == ["alpha", "beta", "gamma"]

    def test_zero_duration_sentence(self):
        """Zero-duration sentences are handled gracefully."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=1000),
            SentenceAudio(sentence_id="s2", duration_ms=0),  # Zero duration
            SentenceAudio(sentence_id="s3", duration_ms=1500),
        ]
        timeline = calculate_timeline(sentences)

        assert len(timeline) == 3
        assert timeline[1].duration_ms == 0
        assert timeline[1].start_ms == timeline[1].end_ms
        # Still no gaps
        assert timeline[0].end_ms == timeline[1].start_ms
        assert timeline[1].end_ms == timeline[2].start_ms

    def test_duration_consistency(self):
        """Duration field matches end - start for all entries."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id=f"s{i}", duration_ms=random.randint(100, 5000))
            for i in range(20)
        ]
        timeline = calculate_timeline(sentences)

        for entry in timeline:
            assert entry.duration_ms == entry.end_ms - entry.start_ms


class TestTimelinePropertyBased:
    """Property-based tests with randomized inputs."""

    def test_1000_random_sentences_no_drift(self):
        """1000 random sentence configurations maintain timeline integrity.

        This is the key property test from the implementation plan:
        verify that timeline doesn't drift regardless of sentence count or durations.
        """
        from worker.media.timeline import calculate_timeline

        for iteration in range(1000):
            # Random number of sentences
            num_sentences = random.randint(1, 50)

            # Random durations
            sentences = [
                SentenceAudio(
                    sentence_id=f"iter{iteration}_s{i}",
                    duration_ms=random.randint(100, 10000)
                )
                for i in range(num_sentences)
            ]

            timeline = calculate_timeline(sentences)

            # Property 1: Count matches
            assert len(timeline) == num_sentences

            # Property 2: Starts at 0
            assert timeline[0].start_ms == 0

            # Property 3: No gaps
            for i in range(len(timeline) - 1):
                assert timeline[i].end_ms == timeline[i + 1].start_ms, \
                    f"Drift detected at iteration {iteration}, sentence {i}"

            # Property 4: Total duration matches sum
            expected_total = sum(s.duration_ms for s in sentences)
            actual_total = timeline[-1].end_ms
            assert actual_total == expected_total, \
                f"Duration drift at iteration {iteration}: expected {expected_total}, got {actual_total}"

            # Property 5: Monotonic
            for i in range(len(timeline) - 1):
                assert timeline[i].start_ms < timeline[i + 1].start_ms


class TestTimelineMaxDuration:
    """Test maximum duration constraints."""

    def test_10_minute_limit(self):
        """Total timeline duration should not exceed 10 minutes (600000 ms)."""
        from worker.media.timeline import calculate_timeline

        # Create sentences totaling exactly 10 minutes
        sentences = [
            SentenceAudio(sentence_id=f"s{i}", duration_ms=60000)  # 1 minute each
            for i in range(10)
        ]

        timeline = calculate_timeline(sentences)
        total_duration_ms = timeline[-1].end_ms

        assert total_duration_ms == 600000  # 10 minutes

    def test_exceeds_10_minute_warning(self):
        """Timeline warns if total duration exceeds 10 minutes."""
        from worker.media.timeline import calculate_timeline

        # Create sentences totaling 11 minutes
        sentences = [
            SentenceAudio(sentence_id=f"s{i}", duration_ms=66000)  # 1.1 minutes each
            for i in range(10)
        ]

        # Should calculate but may log warning
        timeline = calculate_timeline(sentences)
        total_duration_ms = timeline[-1].end_ms

        assert total_duration_ms == 660000  # 11 minutes
        # Implementation should log warning but not fail


class TestTimelineEdgeCases:
    """Edge case tests."""

    def test_very_short_sentences(self):
        """Handle very short sentences (< 100ms)."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="s1", duration_ms=10),
            SentenceAudio(sentence_id="s2", duration_ms=50),
            SentenceAudio(sentence_id="s3", duration_ms=1),
        ]

        timeline = calculate_timeline(sentences)

        assert timeline[0].start_ms == 0
        assert timeline[0].end_ms == 10
        assert timeline[1].start_ms == 10
        assert timeline[1].end_ms == 60
        assert timeline[2].start_ms == 60
        assert timeline[2].end_ms == 61

    def test_very_long_sentence(self):
        """Handle very long single sentence (e.g., 5 minutes)."""
        from worker.media.timeline import calculate_timeline

        sentences = [
            SentenceAudio(sentence_id="long", duration_ms=300000)  # 5 minutes
        ]

        timeline = calculate_timeline(sentences)

        assert timeline[0].start_ms == 0
        assert timeline[0].end_ms == 300000
        assert timeline[0].duration_ms == 300000
