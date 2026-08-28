"""Audio-derived timeline for speech, full-screen inserts and PIP overlays."""

from collections import Counter
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any, Literal, cast


@dataclass(frozen=True)
class StoryboardAsset:
    path: Path
    media_type: Literal["image", "video"]
    duration_ms: int


@dataclass(frozen=True)
class StoryboardOverlay:
    asset: StoryboardAsset
    position: Literal["top_left", "top_right", "bottom_left", "bottom_right"]
    muted: bool = True

    def pixel_coordinates(self, canvas_width: int, canvas_height: int) -> tuple[int, int]:
        width = round(canvas_width * 0.3)
        height = round(canvas_height * 0.3)
        horizontal_margin = round(canvas_width * 0.05)
        vertical_margin = round(canvas_height * 0.05)
        x = horizontal_margin if self.position.endswith("left") else canvas_width - width - horizontal_margin
        y = vertical_margin if self.position.startswith("top") else canvas_height - height - vertical_margin
        return x, y


@dataclass(frozen=True)
class StoryboardInterval:
    kind: Literal["speech", "full_insert"]
    start_ms: int
    end_ms: int
    speech_id: str | None
    asset: StoryboardAsset | None
    audio_source: Literal["speech", "silence", "asset"]
    captions_enabled: bool
    speech_source_start_ms: int | None = None
    overlay: StoryboardOverlay | None = None

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


def _asset(assets: dict[int, StoryboardAsset], raw_id: object) -> StoryboardAsset | None:
    if raw_id is None:
        return None
    if type(raw_id) is not int or raw_id <= 0 or raw_id not in assets:
        raise ValueError(f"storyboard asset {raw_id} is unavailable")
    return assets[raw_id]


def build_storyboard(
    sentences: list[Any],
    speech_segments: list[dict[str, Any]],
    assets: dict[int, StoryboardAsset],
) -> list[StoryboardInterval]:
    """Insert media between speech intervals while retaining speech-source offsets."""
    configs = {str(item.get("id", index)): item for index, item in enumerate(speech_segments)}
    intervals: list[StoryboardInterval] = []
    output_cursor = 0
    speech_cursor = 0

    for index, sentence in enumerate(sentences):
        sentence_id = str(sentence.sentence_id)
        duration_ms = int(sentence.duration_ms)
        config = configs.get(sentence_id) or (speech_segments[index] if index < len(speech_segments) else {})
        overlay_asset = _asset(assets, config.get("overlay_asset_id"))
        position = str(config.get("overlay_position", "bottom_right"))
        if position not in {"top_left", "top_right", "bottom_left", "bottom_right"}:
            raise ValueError(f"unsupported overlay position: {position}")
        typed_position = cast(
            Literal["top_left", "top_right", "bottom_left", "bottom_right"],
            position,
        )
        overlay = (
            StoryboardOverlay(asset=overlay_asset, position=typed_position)
            if overlay_asset is not None
            else None
        )
        intervals.append(
            StoryboardInterval(
                kind="speech",
                start_ms=output_cursor,
                end_ms=output_cursor + duration_ms,
                speech_id=sentence_id,
                asset=None,
                audio_source="speech",
                captions_enabled=True,
                speech_source_start_ms=speech_cursor,
                overlay=overlay,
            )
        )
        output_cursor += duration_ms
        speech_cursor += duration_ms

        insert_asset = _asset(assets, config.get("insert_asset_id"))
        if insert_asset is None:
            continue
        audio_source: Literal["silence", "asset"]
        if insert_asset.media_type == "image":
            duration_seconds = config.get("insert_duration_seconds", 3)
            if type(duration_seconds) not in {int, float} or not 1 <= duration_seconds <= 10:
                raise ValueError("image insert duration must be between 1 and 10 seconds")
            insert_duration_ms = round(duration_seconds * 1000)
            audio_source = "silence"
        else:
            if insert_asset.duration_ms <= 0:
                raise ValueError("video insert duration must be positive")
            insert_duration_ms = insert_asset.duration_ms
            audio_source = "asset"
        intervals.append(
            StoryboardInterval(
                kind="full_insert",
                start_ms=output_cursor,
                end_ms=output_cursor + insert_duration_ms,
                speech_id=None,
                asset=insert_asset,
                audio_source=audio_source,
                captions_enabled=False,
            )
        )
        output_cursor += insert_duration_ms

    return intervals


def validate_storyboard_contract(
    speech_segments: list[dict[str, Any]],
    intervals: list[StoryboardInterval],
    assets: dict[int, StoryboardAsset],
) -> None:
    """Reject missing inserts and discontinuous output timelines."""
    if not intervals or intervals[0].start_ms != 0:
        raise ValueError("storyboard timeline must be continuous from zero")
    if any(
        left.end_ms != right.start_ms
        for left, right in pairwise(intervals)
    ) or any(interval.end_ms <= interval.start_ms for interval in intervals):
        raise ValueError("storyboard timeline must be continuous and increasing")

    configured = Counter(
        segment["insert_asset_id"]
        for segment in speech_segments
        if type(segment.get("insert_asset_id")) is int
    )
    rendered: Counter[int] = Counter()
    for interval in intervals:
        if interval.kind != "full_insert" or interval.asset is None:
            continue
        asset_id = next(
            (asset_id for asset_id, asset in assets.items() if asset == interval.asset),
            None,
        )
        if asset_id is None:
            raise ValueError("full_insert references an unavailable storyboard asset")
        rendered[asset_id] += 1
        if (
            interval.asset.media_type == "video"
            and interval.duration_ms != interval.asset.duration_ms
        ):
            raise ValueError("full_insert video duration does not match its asset")
    if rendered != configured:
        raise ValueError("each configured insert must produce exactly one full_insert")

    expected_duration_ms = sum(interval.duration_ms for interval in intervals)
    if intervals[-1].end_ms != expected_duration_ms:
        raise ValueError("storyboard final duration does not match its intervals")
