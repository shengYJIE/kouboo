# Long-form TTS Integrity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. This project must be executed inline; do not dispatch external agents.

**Goal:** Prevent CosyVoice from dropping content in long scripts by synthesizing at most 50 content characters per segment, verifying every segment at the unchanged 0.85 threshold, retrying one failed segment once, and preserving subtitle/storyboard alignment.

**Architecture:** Keep the change inside `gpu_worker/worker/generation.py`. Reuse `ChineseSegmenter(max_sentence_length=50)` to expand existing output sentences, merge any punctuation-only remainder into the preceding child, carry each source sentence ID into its child segments, verify TTS immediately, aggregate the already-produced verification results before LstmSync, and map any full-screen insertion only to the last child of its source sentence.

**Tech Stack:** Python 3.11, asyncio, pytest, existing CosyVoice/Whisper adapters and storyboard models.

---

### Task 1: Define the 50-character segmentation and alignment contract

**Files:**
- Modify: `gpu_worker/tests/tts/test_content_integrity.py`
- Modify: `gpu_worker/worker/generation.py`

- [ ] **Step 1: Write the failing segmentation tests**

Add tests that call a new `_expand_tts_segments(sentences, emotions)` helper and assert:

```python
def test_tts_segments_never_exceed_fifty_content_characters():
    text = "甲" * 100 + "。" + "乙" * 100 + "。"
    segments = _expand_tts_segments([text], ["neutral"])

    assert "".join(item.text for item in segments) == text
    assert all(len(_content_chars(item.text)) <= 50 for item in segments)
    assert [item.source_index for item in segments] == [0, 0, 0, 0]
    assert segments[-1].is_source_end is True


def test_tts_segments_preserve_source_emotion_and_boundaries():
    segments = _expand_tts_segments(
        ["甲" * 60 + "。", "第二句。"],
        ["happy", "neutral"],
    )

    assert [(item.source_index, item.emotion) for item in segments] == [
        (0, "happy"),
        (0, "happy"),
        (1, "neutral"),
    ]
    assert [item.is_source_end for item in segments] == [False, True, True]
```

- [ ] **Step 2: Run the tests and verify RED**

Run:

```powershell
cd gpu_worker
python -m pytest tests/tts/test_content_integrity.py -q
```

Expected: collection fails because `_expand_tts_segments` does not exist.

- [ ] **Step 3: Implement the minimal segmentation helper**

In `generation.py`, add a frozen `_TtsSegment` dataclass and `_expand_tts_segments`. Use `ChineseSegmenter(max_sentence_length=50)` for each source sentence, attach a punctuation-only child to the preceding child, duplicate its emotion, preserve the source index, and set `is_source_end` only on the final child. Reject mismatched sentence/emotion counts.

```python
@dataclass(frozen=True)
class _TtsSegment:
    text: str
    emotion: str
    source_index: int
    is_source_end: bool


def _expand_tts_segments(sentences: list[str], emotions: list[str]) -> list[_TtsSegment]:
    if len(sentences) != len(emotions):
        raise ValueError("sentence and emotion count mismatch")
    expanded: list[_TtsSegment] = []
    segmenter = ChineseSegmenter(max_sentence_length=50)
    for source_index, (sentence, emotion) in enumerate(zip(sentences, emotions)):
        child_texts: list[str] = []
        for child in segmenter.split(sentence):
            if not _content_chars(child.text) and child_texts:
                child_texts[-1] += child.text
            else:
                child_texts.append(child.text)
        for child_index, child_text in enumerate(child_texts):
            expanded.append(
                _TtsSegment(
                    text=child_text,
                    emotion=emotion,
                    source_index=source_index,
                    is_source_end=child_index == len(child_texts) - 1,
                )
            )
    return expanded
```

- [ ] **Step 4: Run the focused tests and verify GREEN**

Run the command from Step 2. Expected: all content-integrity tests pass.

### Task 2: Verify each TTS segment and retry only the failed segment

**Files:**
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`
- Modify: `gpu_worker/worker/generation.py`

- [ ] **Step 1: Write failing per-segment gate and retry tests**

Add one integration test with a confirmed 120-character script. The fake TTS returns a distinct path per attempt. Fake ASR returns unrelated text for segment index 1 on its first attempt and the supplied `initial_prompt` thereafter. Assert that:

```python
assert synthesized_indexes == [0, 1, 1, 2]
assert asr_prompts == expected_short_segments + [expected_short_segments[1]]
assert not first_failed_path.exists()
```

Add a second test where segment 1 fails both attempts and assert:

```python
with pytest.raises(
    RuntimeError,
    match=r"TTS segment 1 content mismatch: coverage=.*confidence=.*",
):
    await generation.run_generation(ctx, payload)
assert lipsync_calls == 0
```

- [ ] **Step 2: Run the two new tests and verify RED**

Run:

```powershell
cd gpu_worker
python -m pytest tests/integration/test_generation_contract.py -q
```

Expected: assertions fail because the current pipeline synthesizes once per 100-character segment and verifies only concatenated audio.

- [ ] **Step 3: Implement immediate verification and one retry**

Replace the current TTS loop with the expanded segments. For each short segment:

1. call `tts.synthesize`;
2. call `asr.transcribe` with only that segment as `initial_prompt`;
3. call `assert_tts_content_matches` at the unchanged default threshold;
4. on the first mismatch, delete `result.audio_path` with `Path.unlink(missing_ok=True)` and repeat once;
5. on the second mismatch, raise `TTS segment {index} content mismatch` while retaining the coverage/confidence suffix from the original error.

Store the successful verification result beside the audio path. Do not retry ASR/model-loading failures that are not content mismatches.

- [ ] **Step 4: Aggregate existing verification results without another long ASR request**

Before LstmSync, join the successful expected short-segment texts and their successful transcripts, compute the same ordered coverage at 0.85, and require every stored confidence to be positive. Remove the existing single `asr.transcribe(audio_path=concatenated_audio, ...)` call. This proves the full script from the already-verified short segments without submitting a 60+ second Whisper request.

- [ ] **Step 5: Run focused integration tests and verify GREEN**

Run the command from Step 2. Expected: all generation contract tests pass, and no test observes a single concatenated-audio ASR request.

### Task 3: Preserve subtitles and full-screen insertion alignment

**Files:**
- Modify: `gpu_worker/tests/integration/test_generation_contract.py`
- Modify: `gpu_worker/worker/generation.py`

- [ ] **Step 1: Write the failing alignment test**

Extend the storyboard integration test so source sentence 0 is longer than 50 characters and has `insert_asset_id=10`. Assert:

```python
assert [event.text for event in request.caption_events] == synthesized_short_segments
assert [item.kind for item in request.storyboard] == [
    "speech",
    "speech",
    "full_insert",
    "speech",
]
assert request.storyboard[0].speech_id == "0"
assert request.storyboard[1].speech_id == "1"
```

The full-screen insertion must occur only after the last child of source sentence 0.

- [ ] **Step 2: Run the alignment test and verify RED**

Run:

```powershell
cd gpu_worker
python -m pytest tests/integration/test_generation_contract.py::test_generation_builds_storyboard_and_downloads_each_asset_once -q
```

Expected: the current 100-character output list does not create the required short child intervals.

- [ ] **Step 3: Map source configuration to short child segments**

Build an internal speech configuration list parallel to the expanded TTS segments. Copy overlay configuration to every child. Copy `insert_asset_id`, `insert_media_type`, and `insert_duration_seconds` only to a child whose `is_source_end` is true. Assign sequential child IDs so `SentenceInput`, caption events, and storyboard use one consistent index space.

- [ ] **Step 4: Run focused tests and verify GREEN**

Run all generation contract tests. Expected: all pass and the insertion follows the final child.

### Task 4: Regression and candidate verification

**Files:**
- Modify only if a failing test identifies a defect directly caused by Tasks 1–3.

- [ ] **Step 1: Run the complete GPU Worker test suite**

```powershell
cd gpu_worker
python -m pytest -q
```

Expected: zero failures.

- [ ] **Step 2: Run repository acceptance tests that cover memory and generation contracts**

```powershell
python -m pytest tests/acceptance/test_memory_baseline.py -q
```

Expected: zero failures; candidate memory entries remain unlocked.

- [ ] **Step 3: Run static checks available in the repository**

```powershell
cd gpu_worker
python -m mypy worker
```

Expected: zero type errors. If the repository environment has no configured mypy executable, report that exact environmental gap and do not substitute a weaker claim.

- [ ] **Step 4: Commit the implementation candidate**

Stage only the production/test files touched by Tasks 1–3 and this plan. Do not stage Flutter mock newline differences or generated Windows registrant files.

```powershell
git add -- gpu_worker/worker/generation.py gpu_worker/tests/tts/test_content_integrity.py gpu_worker/tests/integration/test_generation_contract.py docs/superpowers/plans/2026-08-13-long-form-tts-integrity-plan.md
git diff --cached --check
git commit -m "fix: verify long-form TTS by short segment"
```

- [ ] **Step 5: Stop at the deployment approval gate**

Report the candidate commit, focused/full test counts, type-check evidence, exact RTX release currently running, and rollback target. Do not stop or replace PID 4380 and do not deploy to RTX/ECS until the user explicitly approves the candidate deployment.
