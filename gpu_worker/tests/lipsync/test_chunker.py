import pytest

from gpu_worker.worker.capabilities.lipsync.chunker import iter_chunks


def test_sentence_boundaries_are_preferred_and_chunks_are_contiguous():
    chunks = list(iter_chunks(150_000, sentence_boundaries_ms=[50_000, 90_000, 130_000], max_chunk_ms=60_000))
    assert [(c.start_ms, c.end_ms) for c in chunks] == [
        (0, 50_000),
        (50_000, 90_000),
        (90_000, 130_000),
        (130_000, 150_000),
    ]
    assert all(left.end_ms == right.start_ms for left, right in zip(chunks, chunks[1:]))
    assert all(left.end_frame == right.start_frame for left, right in zip(chunks, chunks[1:]))


def test_fixed_limit_is_used_when_no_sentence_boundary_fits():
    chunks = list(iter_chunks(130_000, max_chunk_ms=60_000))
    assert [(c.start_ms, c.end_ms) for c in chunks] == [(0, 60_000), (60_000, 120_000), (120_000, 130_000)]


def test_ten_minute_api_is_lazy_and_rejects_over_limit():
    chunks = iter_chunks(600_000, max_chunk_ms=60_000)
    assert not isinstance(chunks, list)
    assert sum(chunk.frame_count for chunk in chunks) == 15_000
    with pytest.raises(ValueError, match="10 minutes"):
        list(iter_chunks(600_001))


def test_never_emits_zero_frame_tail_chunk():
    chunks = list(
        iter_chunks(
            60_001,
            sentence_boundaries_ms=[59_999],
            max_chunk_ms=60_000,
        )
    )
    assert all(chunk.frame_count > 0 for chunk in chunks)
    assert chunks[-1].end_ms == 60_001


def test_rejects_duration_shorter_than_one_frame():
    with pytest.raises(ValueError, match="one frame"):
        list(iter_chunks(1))
