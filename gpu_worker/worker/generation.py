"""Complete ASR-to-render generation flow for one leased task."""
import asyncio
import logging
import math
import re
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, cast

from app.projects.scene_schemas import PipConfig, PipPosition, Scene, SceneMode
from app.renders.cover_schemas import CoverConfig
from worker.capabilities.asr.segmenter import ChineseSegmenter
from worker.capabilities.asr.whisper_adapter import WhisperAdapter
from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
from worker.capabilities.copywriting.schemas import RewriteRequest
from worker.capabilities.lipsync.pipeline import LipsyncCancelled, execute_segmented_lipsync
from worker.capabilities.tts.cosyvoice_adapter import CosyVoiceAdapter
from worker.capabilities.tts.schemas import SynthesisRequest, VoiceProfile
from worker.failures import PermanentTaskError
from worker.media.audio_concat import concatenate_audio
from worker.media.captions import (
    CaptionEvent,
    caption_display_width,
    split_caption_phrases,
)
from worker.media.caption_templates import resolve_template
from worker.media.ffmpeg import (
    extract_preview_command,
    normalize_video_command,
    normalize_voice_reference_command,
    run_checked,
)
from worker.media.final_render import RenderRequest, SentenceInput, render_video
from worker.media.scenes import get_asset_info, validate_storyboard_video_asset
from worker.media.storyboard import (
    StoryboardAsset,
    StoryboardInterval,
    build_storyboard,
    validate_storyboard_contract,
)

logger = logging.getLogger(__name__)


def _log_timing(task_id: int, stage: str, duration_seconds: float) -> None:
    logger.info(
        "generation_timing task_id=%s stage=%s duration_ms=%s",
        task_id,
        stage,
        round(duration_seconds * 1000),
    )


def _raise_if_cancelled(ctx, stage: str) -> None:
    if ctx.cancel_check():
        raise LipsyncCancelled(f"Task cancelled before {stage}")


def _content_chars(text: str) -> str:
    return "".join(re.findall(r"[\w\u4e00-\u9fff]", text.casefold()))


@dataclass(frozen=True)
class _TtsSegment:
    text: str
    emotion: str
    source_index: int
    is_source_end: bool


def _expand_tts_segments(
    sentences: list[str], emotions: list[str]
) -> list[_TtsSegment]:
    if len(sentences) != len(emotions):
        raise ValueError("sentence and emotion count mismatch")
    expanded: list[_TtsSegment] = []
    segmenter = ChineseSegmenter(max_sentence_length=25)
    for source_index, (sentence, emotion) in enumerate(zip(sentences, emotions)):
        child_texts: list[str] = []
        for child in segmenter.split(sentence):
            if not _content_chars(child.text) and child_texts:
                child_texts[-1] += child.text
            else:
                child_texts.append(child.text)
        if (
            len(child_texts) > 1
            and len(_content_chars(child_texts[0])) < 6
            and len(_content_chars(child_texts[0] + child_texts[1])) <= 25
        ):
            child_texts[0] += child_texts.pop(1)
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


def _expand_speech_configs(
    segments: list[_TtsSegment], configs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    if not configs:
        return []
    by_id = {str(item.get("id", index)): item for index, item in enumerate(configs)}
    expanded = []
    for child_index, segment in enumerate(segments):
        source = dict(
            by_id.get(str(segment.source_index))
            or (configs[segment.source_index] if segment.source_index < len(configs) else {})
        )
        source["id"] = str(child_index)
        source["text"] = segment.text
        if not segment.is_source_end:
            source.pop("insert_asset_id", None)
            source.pop("insert_media_type", None)
            source.pop("insert_duration_seconds", None)
        expanded.append(source)
    return expanded


def assert_tts_content_matches(
    expected: str,
    actual: str,
    *,
    confidence: float,
    minimum_coverage: float = 0.85,
) -> None:
    expected_chars = _content_chars(expected)
    actual_chars = _content_chars(actual)
    if not expected_chars:
        raise RuntimeError("TTS content mismatch: empty expected text")
    if not actual_chars:
        raise RuntimeError(
            f"TTS content mismatch: coverage=0.000, confidence={confidence:.3f}"
        )
    matched = 0
    cursor = 0
    for character in expected_chars:
        found = actual_chars.find(character, cursor)
        if found >= 0:
            matched += 1
            cursor = found + 1
    coverage = matched / len(expected_chars)
    if confidence <= 0 or coverage < minimum_coverage:
        raise RuntimeError(
            f"TTS content mismatch: coverage={coverage:.3f}, confidence={confidence:.3f}"
        )


def _asset_id(input_data: dict[str, Any], key: str) -> int:
    value = input_data.get(key)
    if type(value) is not int or value <= 0:
        raise ValueError(f"{key} must be a positive integer")
    return value


async def _download_asset(ctx, asset_id: int, destination: Path) -> Path:
    if ctx.storage is None or ctx.backend_client is None or not ctx.worker_id or not ctx.lease_token:
        raise RuntimeError("lease-scoped asset download requires Worker identity")
    return await ctx.storage.download_asset(
        asset_id,
        destination,
        ctx.backend_client,
        task_id=ctx.task_id,
        worker_id=ctx.worker_id,
        lease_token=ctx.lease_token,
    )


def _caption_events(
    sentences: list[str],
    durations_ms: list[int],
    config: dict[str, Any] | None = None,
    storyboard: list[StoryboardInterval] | None = None,
) -> list[CaptionEvent]:
    config = config or {}
    raw_size = config.get("font_size", 72)
    font_size = (
        72
        if type(raw_size) not in {int, float} or raw_size < 56
        else min(120, round(raw_size))
    )
    position = str(config.get("position", "bottom")).lower()
    y_normalized = 0.15 if position in {"top", "顶部"} else 0.5 if position in {"middle", "center", "中部"} else 0.85
    template = resolve_template(str(config.get("template", "simple_white")))
    color_value = config.get("color_value")
    if type(color_value) is not int:
        color_value = None
    if color_value is not None and template.allow_user_color:
        text_color_rgb = (
            (color_value >> 16) & 0xFF,
            (color_value >> 8) & 0xFF,
            color_value & 0xFF,
        )
        text_color_alpha = ((color_value >> 24) & 0xFF) / 255
    else:
        text_color_rgb = template.text_color_rgb
        text_color_alpha = template.text_color_alpha
    events = []
    speech_intervals = (
        [interval for interval in storyboard if interval.kind == "speech"]
        if storyboard is not None
        else []
    )
    start_ms = 0
    for sentence_index, (text, duration_ms) in enumerate(zip(sentences, durations_ms)):
        if speech_intervals:
            start_ms = speech_intervals[sentence_index].start_ms
        phrases = split_caption_phrases(text)
        weights = [caption_display_width(phrase) for phrase in phrases]
        total_weight = max(1, sum(weights))
        elapsed_weight = 0
        for index, (phrase, weight) in enumerate(zip(phrases, weights)):
            phrase_start = start_ms + duration_ms * elapsed_weight // total_weight
            elapsed_weight += weight
            phrase_end = (
                start_ms + duration_ms
                if index == len(phrases) - 1
                else start_ms + duration_ms * elapsed_weight // total_weight
            )
            events.append(CaptionEvent(
                start_ms=phrase_start,
                end_ms=phrase_end,
                text=phrase,
                font_family=template.font_family,
                font_size=font_size,
                text_color_rgb=text_color_rgb,
                text_color_alpha=text_color_alpha,
                stroke_color_rgb=template.stroke_color_rgb,
                stroke_width=template.stroke_width,
                background_enabled=template.background_enabled,
                background_color_rgb=template.background_color_rgb,
                background_alpha=template.background_alpha,
                background_padding=template.background_padding,
                x_normalized=0.5,
                y_normalized=min(0.88, max(0.12, y_normalized)),
                horizontal_align="center",
                animation=template.enter_animation,
                animation_duration_ms=template.enter_duration_ms,
                exit_animation=template.exit_animation,
                exit_animation_duration_ms=template.exit_duration_ms,
                shadow_enabled=template.shadow_enabled,
                shadow_color_rgb=template.shadow_color_rgb,
                shadow_alpha=template.shadow_alpha,
                shadow_offset=template.shadow_offset,
            ))
        start_ms += duration_ms
    return events


def _pip_position(value: object) -> PipPosition:
    normalized = str(value or "bottom_right").replace("Left", "_left").replace(
        "Right", "_right"
    ).lower()
    try:
        return PipPosition(normalized)
    except ValueError:
        return PipPosition.BOTTOM_RIGHT


def _render_scenes(
    configs: list[dict[str, Any]],
    durations_ms: list[int],
    asset_paths: dict[int, Path],
) -> list[Scene]:
    scenes: list[Scene] = []
    start_ms = 0
    for index, duration_ms in enumerate(durations_ms):
        midpoint_seconds = (start_ms + duration_ms / 2) / 1000
        start_ms += duration_ms
        selected = next(
            (
                scene
                for scene in configs
                if float(scene.get("start_seconds", 0))
                <= midpoint_seconds
                < float(scene.get("end_seconds", 0))
            ),
            None,
        )
        if selected is None:
            continue
        asset_id = selected.get("asset_id")
        if type(asset_id) is not int or asset_id not in asset_paths:
            raise ValueError("scene asset is unavailable")
        raw_mode = str(selected.get("mode", "")).lower()
        mode = SceneMode.FULLSCREEN if raw_mode in {"fullscreen", "full_screen"} else SceneMode.PIP
        scenes.append(
            Scene(
                sentence_id=str(index),
                mode=mode,
                asset_path=asset_paths[asset_id],
                pip_config=(
                    PipConfig(position=_pip_position(selected.get("pip_position")))
                    if mode == SceneMode.PIP
                    else None
                ),
            )
        )
    return scenes


async def run_generation(ctx, input_data: dict[str, Any]) -> dict[str, Any]:
    """Run the existing adapters and media functions in one trusted process."""
    voice_id = _asset_id(input_data, "voice_asset_id")
    avatar_id = _asset_id(input_data, "avatar_asset_id")
    reference_text = str(input_data.get("voice_reference_text", "")).strip()
    if not reference_text:
        raise ValueError("voice_reference_text required")

    ctx.workspace.mkdir(parents=True, exist_ok=True)
    ctx.stage_update("resources", 0)
    confirmed_script = str(input_data.get("script", "")).strip()
    asset_download_started = time.monotonic()
    source_path = None
    if not confirmed_script:
        source_id = _asset_id(input_data, "source_audio_asset_id")
        source_path = await _download_asset(
            ctx, source_id, ctx.workspace / "source_audio"
        )
    raw_voice_path = await _download_asset(
        ctx, voice_id, ctx.workspace / "voice_reference.input"
    )
    avatar_path = await _download_asset(ctx, avatar_id, ctx.workspace / "avatar.mp4")
    raw_scene_configs = input_data.get("scenes", [])
    if not isinstance(raw_scene_configs, list) or any(
        not isinstance(scene, dict) for scene in raw_scene_configs
    ):
        raise ValueError("scenes must be a list of objects")
    subtitle_config = input_data.get("subtitle") or {}
    if not isinstance(subtitle_config, dict):
        raise ValueError("subtitle must be an object")
    cover_data = input_data.get("cover")
    cover_config = CoverConfig.model_validate(cover_data) if cover_data else None
    speech_segments = input_data.get("speech_segments") or []
    if not isinstance(speech_segments, list) or any(
        not isinstance(segment, dict) for segment in speech_segments
    ):
        raise ValueError("speech_segments must be a list of objects")
    scene_asset_paths: dict[int, Path] = {}
    referenced_asset_ids: set[int] = set()
    for scene in raw_scene_configs:
        asset_id = scene.get("asset_id")
        if asset_id is None:
            continue
        if type(asset_id) is not int or asset_id <= 0:
            raise ValueError("scene asset_id must be a positive integer")
        referenced_asset_ids.add(asset_id)
    for segment in speech_segments:
        for key in ("overlay_asset_id", "insert_asset_id"):
            asset_id = segment.get(key)
            if asset_id is None:
                continue
            if type(asset_id) is not int or asset_id <= 0:
                raise ValueError(f"{key} must be a positive integer")
            referenced_asset_ids.add(asset_id)
    for asset_id in sorted(referenced_asset_ids):
        scene_asset_paths[asset_id] = await _download_asset(
            ctx, asset_id, ctx.workspace / f"scene_asset_{asset_id}"
        )
    ctx.stage_update("resources", 100)
    _log_timing(
        ctx.task_id,
        "asset_download",
        time.monotonic() - asset_download_started,
    )

    _raise_if_cancelled(ctx, "voice normalization")
    voice_path = ctx.workspace / "voice_reference.wav"
    await asyncio.to_thread(
        run_checked,
        normalize_voice_reference_command(raw_voice_path, voice_path),
    )

    asr = ctx.models.get("asr") or WhisperAdapter(
        model_size=input_data.get("whisper_model", "base"), device="cuda"
    )

    if confirmed_script:
        output_sentences = [
            segment.text for segment in ChineseSegmenter().split(confirmed_script)
        ]
        emotions = ["neutral"] * len(output_sentences)
    else:
        _raise_if_cancelled(ctx, "ASR")
        transcription = await asyncio.to_thread(
            cast(Any, asr).transcribe,
            audio_path=source_path,
            language=input_data.get("language", "zh"),
            word_timestamps=True,
        )
        sentences = [
            segment.text for segment in ChineseSegmenter().split(transcription.text)
        ]
        if not sentences:
            raise ValueError("ASR produced no sentences")

        _raise_if_cancelled(ctx, "rewrite")
        rewrite = ctx.models.get("rewrite") or QwenAdapter(device="cuda")
        rewritten = await asyncio.to_thread(
            rewrite.rewrite,
            RewriteRequest(
                sentences=sentences,
                style_prompt=input_data.get("style_prompt"),
                preserve_emotion=False,
            ),
        )
        if len(rewritten.rewritten_sentences) != len(sentences):
            raise RuntimeError("rewrite sentence count mismatch")
        output_sentences = rewritten.rewritten_sentences
        emotions = [getattr(value, "value", str(value)) for value in rewritten.emotions]
    if not output_sentences:
        raise ValueError("script produced no sentences")

    tts_segments = _expand_tts_segments(output_sentences, emotions)
    output_sentences = [segment.text for segment in tts_segments]
    expanded_speech_segments = _expand_speech_configs(tts_segments, speech_segments)

    _raise_if_cancelled(ctx, "TTS")
    tts = ctx.models.get("tts") or CosyVoiceAdapter(
        cache_dir=ctx.workspace / "tts_cache", device="cuda"
    )
    voice_profile = VoiceProfile(
        voice_id=str(voice_id),
        reference_audio=voice_path,
        reference_text=reference_text,
        sample_rate=24000,
        language=input_data.get("language", "zh-CN"),
    )
    audio_paths: list[Path] = []
    durations_ms: list[int] = []
    tts_duration = 0.0
    whisper_validation_duration = 0.0
    for index, segment in enumerate(tts_segments):
        _raise_if_cancelled(ctx, f"TTS sentence {index}")
        for attempt in range(2):
            stage_started = time.monotonic()
            result = await asyncio.to_thread(
                tts.synthesize,
                SynthesisRequest(
                    text=segment.text,
                    voice_profile=voice_profile,
                    emotion=segment.emotion,
                    sentence_id=str(index),
                ),
            )
            tts_duration += time.monotonic() - stage_started
            try:
                stage_started = time.monotonic()
                verification = await asyncio.to_thread(
                    asr.transcribe,
                    audio_path=Path(result.audio_path),
                    language=input_data.get("language", "zh"),
                    word_timestamps=False,
                    initial_prompt=segment.text,
                )
                whisper_validation_duration += time.monotonic() - stage_started
            except ValueError as error:
                whisper_validation_duration += time.monotonic() - stage_started
                if str(error) != "未检测到语音":
                    raise
                content_error = RuntimeError(
                    "TTS content mismatch: coverage=0.000, confidence=0.000"
                )
            else:
                try:
                    assert_tts_content_matches(
                        segment.text,
                        verification.text,
                        confidence=verification.confidence,
                    )
                except RuntimeError as error:
                    content_error = error
                    requested_language = input_data.get("language", "zh")
                    if (
                        str(requested_language).lower().startswith("zh")
                        and len(re.findall(r"[A-Za-z]", segment.text))
                        > len(re.findall(r"[\u4e00-\u9fff]", segment.text))
                    ):
                        stage_started = time.monotonic()
                        try:
                            verification = await asyncio.to_thread(
                                asr.transcribe,
                                audio_path=Path(result.audio_path),
                                language=None,
                                word_timestamps=False,
                                initial_prompt=segment.text,
                            )
                            assert_tts_content_matches(
                                segment.text,
                                verification.text,
                                confidence=verification.confidence,
                            )
                        except ValueError as fallback_error:
                            if str(fallback_error) != "未检测到语音":
                                raise
                        except RuntimeError as fallback_error:
                            content_error = fallback_error
                        else:
                            break
                        finally:
                            whisper_validation_duration += (
                                time.monotonic() - stage_started
                            )
                else:
                    break
            if content_error:
                Path(result.audio_path).unlink(missing_ok=True)
                if attempt == 1:
                    detail = str(content_error).removeprefix(
                        "TTS content mismatch: "
                    )
                    raise PermanentTaskError(
                        "TTS_CONTENT_MISMATCH",
                        f"TTS segment {index} content mismatch: {detail}",
                    ) from content_error
        audio_paths.append(Path(result.audio_path))
        durations_ms.append(round(result.duration * 1000))
        ctx.stage_update("speech", round((index + 1) / len(tts_segments) * 100))
    _log_timing(ctx.task_id, "tts", tts_duration)
    _log_timing(
        ctx.task_id,
        "whisper_validation",
        whisper_validation_duration,
    )

    storyboard_started = time.monotonic()
    storyboard_assets: dict[int, StoryboardAsset] = {}
    storyboard_asset_ids = {
        asset_id
        for segment in speech_segments
        for asset_id in (
            segment.get("overlay_asset_id"),
            segment.get("insert_asset_id"),
        )
        if type(asset_id) is int
    }
    for asset_id in storyboard_asset_ids:
        path = scene_asset_paths[asset_id]
        usages = [
            (segment.get(f"{field}_media_type"), field == "insert")
            for segment in speech_segments
            for field in ("overlay", "insert")
            if segment.get(f"{field}_asset_id") == asset_id
        ]
        media_types = {
            str(media_type).lower()
            for media_type, _ in usages
            if media_type is not None
        }
        if len(media_types) > 1:
            raise ValueError(f"conflicting storyboard media types for asset {asset_id}")
        media_type = next(iter(media_types), "video")
        if media_type not in {"image", "video"}:
            raise ValueError(f"unsupported storyboard media type: {media_type}")
        typed_media_type = cast(Literal["image", "video"], media_type)
        asset_info = get_asset_info(path) if media_type == "video" else None
        if asset_info is not None:
            validate_storyboard_video_asset(
                asset_id,
                asset_info,
                require_audio=any(require_audio for _, require_audio in usages),
            )
        storyboard_assets[asset_id] = StoryboardAsset(
            path=path,
            media_type=typed_media_type,
            duration_ms=asset_info.duration_ms if asset_info is not None else 0,
        )
    sentence_inputs = [
        SentenceInput(
            sentence_id=str(index),
            audio_path=str(path),
            duration_ms=durations_ms[index],
        )
        for index, path in enumerate(audio_paths)
    ]
    storyboard = (
        build_storyboard(sentence_inputs, expanded_speech_segments, storyboard_assets)
        if expanded_speech_segments
        else None
    )
    if storyboard is not None:
        validate_storyboard_contract(
            expanded_speech_segments,
            storyboard,
            storyboard_assets,
        )
    _log_timing(
        ctx.task_id,
        "storyboard",
        time.monotonic() - storyboard_started,
    )

    _raise_if_cancelled(ctx, "audio concatenation")
    concatenated_audio = ctx.workspace / "concatenated_audio.wav"
    concat_result = await asyncio.to_thread(
        concatenate_audio,
        audio_paths,
        concatenated_audio,
        target_sample_rate=16000,
        target_channels=1,
        crossfade_ms=0,
    )
    if not concat_result.success:
        raise RuntimeError(f"audio concatenation failed: {concat_result.error}")
    if concat_result.total_duration_ms > 600_000:
        raise ValueError("generated audio exceeds 10 minutes")

    _raise_if_cancelled(ctx, "LstmSync")
    lipsync_started = time.monotonic()
    ctx.stage_update("lipsync", 0)

    def update_lipsync_progress(completed: int, total: int) -> None:
        if total > 0:
            ctx.stage_update("lipsync", round(completed / total * 100))

    normalized_avatar = ctx.workspace / "normalized_avatar.mp4"
    await asyncio.to_thread(
        run_checked,
        normalize_video_command(
            avatar_path,
            normalized_avatar,
            duration_seconds=math.ceil(concat_result.total_duration_ms / 1000),
        ),
    )
    lipsynced_path = ctx.workspace / "lipsynced.mp4"
    await asyncio.to_thread(
        execute_segmented_lipsync,
        normalized_video=normalized_avatar,
        normalized_audio=concatenated_audio,
        duration_ms=concat_result.total_duration_ms,
        workspace=ctx.workspace / "lipsync_segments",
        output_path=lipsynced_path,
        weights_path=ctx.models.get("lstmsync_weights"),
        hubert_path=ctx.models.get("hubert_model"),
        checkpoints_path=ctx.models.get("checkpoints"),
        runner=ctx.models.get("lstmsync_runner"),
        run=subprocess.run,
        cancel_check=ctx.cancel_check,
        progress_update=update_lipsync_progress,
    )
    _log_timing(ctx.task_id, "lstmsync", time.monotonic() - lipsync_started)

    _raise_if_cancelled(ctx, "render")
    ctx.stage_update("render", 0)

    def update_render_progress(value: int) -> None:
        ctx.stage_update("render", round((max(70, min(value, 95)) - 70) / 25 * 100))

    final_path = ctx.workspace / "final_video.mp4"
    caption_events = (
        _caption_events(
            output_sentences,
            durations_ms,
            subtitle_config,
            storyboard,
        )
        if subtitle_config.get("enabled", True)
        else None
    )
    render_result = await asyncio.to_thread(
        render_video,
        RenderRequest(
            sentences=sentence_inputs,
            avatar_video_path=str(lipsynced_path),
            output_path=str(final_path),
            caption_events=caption_events,
            task_id=ctx.task_id,
            scenes=(
                _render_scenes(raw_scene_configs, durations_ms, scene_asset_paths)
                or None
            )
            if storyboard is None
            else None,
            storyboard=storyboard,
            cover_config=cover_config,
        ),
        cancel_check=ctx.cancel_check,
        progress_update=update_render_progress,
    )

    _raise_if_cancelled(ctx, "final upload")
    final_video_s3_key = f"outputs/task_{ctx.task_id}/final_video.mp4"
    cover_path: Path | None = (
        Path(render_result.cover_path) if render_result.cover_path else None
    )
    if cover_config is not None and cover_path is None:
        raise PermanentTaskError(
            "MEDIA_VALIDATION_FAILED", "configured cover was not rendered"
        )
    if cover_path is not None and (
        not cover_path.is_file() or cover_path.stat().st_size <= 0
    ):
        raise PermanentTaskError(
            "MEDIA_VALIDATION_FAILED", "rendered cover is missing or empty"
        )
    cover_is_jpeg = cover_path is not None and cover_path.suffix.lower() in {
        ".jpg",
        ".jpeg",
    }
    finalize_total = 3 + int(cover_path is not None and not cover_is_jpeg)
    finalize_completed = 0

    def finalize_step() -> None:
        nonlocal finalize_completed
        finalize_completed += 1
        ctx.stage_update("finalize", round(finalize_completed / finalize_total * 100))

    oss_upload_duration = 0.0
    upload_started = time.monotonic()
    final_video_url = await ctx.storage.upload_to_s3(
        Path(render_result.video_path),
        final_video_s3_key,
        content_type="video/mp4",
    )
    oss_upload_duration += time.monotonic() - upload_started
    finalize_step()
    preview_path: Path = (
        cover_path if cover_path is not None and cover_is_jpeg else ctx.workspace / "preview.jpg"
    )
    if not cover_is_jpeg:
        await asyncio.to_thread(
            run_checked,
            extract_preview_command(Path(render_result.video_path), preview_path),
        )
        if not preview_path.is_file() or preview_path.stat().st_size <= 0:
            raise PermanentTaskError(
                "MEDIA_VALIDATION_FAILED", "preview extraction produced an empty file"
            )
        finalize_step()
    preview_object_key = f"outputs/task_{ctx.task_id}/preview.jpg"
    upload_started = time.monotonic()
    await ctx.storage.upload_to_s3(
        preview_path,
        preview_object_key,
        content_type="image/jpeg",
    )
    oss_upload_duration += time.monotonic() - upload_started
    finalize_step()
    cover_url = None
    if cover_path is not None:
        _raise_if_cancelled(ctx, "cover upload")
        upload_started = time.monotonic()
        cover_url = await ctx.storage.upload_to_s3(
            cover_path,
            f"outputs/task_{ctx.task_id}/cover{cover_path.suffix}",
            content_type="image/jpeg" if cover_path.suffix.lower() in {".jpg", ".jpeg"} else "video/mp4",
        )
        oss_upload_duration += time.monotonic() - upload_started
        finalize_step()
    _log_timing(ctx.task_id, "oss_upload", oss_upload_duration)

    return {
        "final_video_url": final_video_url,
        "final_video_s3_key": final_video_s3_key,
        "final_video_size_bytes": final_path.stat().st_size,
        "preview_object_key": preview_object_key,
        "cover_url": cover_url,
        "sentences": output_sentences,
        "duration_ms": render_result.total_duration_ms,
        "timeline": [asdict(entry) for entry in render_result.timeline],
    }
