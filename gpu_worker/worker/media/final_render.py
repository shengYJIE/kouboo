"""最终渲染编排模块。

协调整个视频渲染流水线的 6 个步骤：
1. 验证输入（文件存在性、参数合法性）
2. 计算时间轴（sentence duration → timeline）
3. 拼接音频（multiple audio files → single audio）
4. 渲染字幕（video + captions → video with captions）
5. 渲染场景（video + scenes → final video）
6. 生成封面（final video → cover image/video）

提供原子性保证：失败时清理临时文件，不留半成品。
"""
import json
import logging
import math
import subprocess
import time
from pathlib import Path
from typing import Callable, List, Optional

from pydantic import BaseModel, Field

from app.projects.scene_schemas import Scene
from app.renders.cover_schemas import CoverConfig
from worker.capabilities.lipsync.pipeline import LipsyncCancelled
from worker.media.audio_concat import concatenate_audio, get_audio_info
from worker.media.captions import CaptionEvent, CaptionRenderRequest, render_captions
from worker.media.cover import generate_cover
from worker.media.ffmpeg import run_checked
from worker.media.scenes import (
    SceneRenderRequest,
    StoryboardRenderRequest,
    render_scenes,
    render_storyboard,
)
from worker.media.storyboard import StoryboardInterval
from worker.media.timeline import TimelineEntry, calculate_timeline

logger = logging.getLogger(__name__)
_run_ffprobe = subprocess.run


def _log_render_timing(task_id: int | None, stage: str, started: float) -> None:
    if task_id is None:
        return
    logger.info(
        "generation_timing task_id=%s stage=%s duration_ms=%s",
        task_id,
        stage,
        round((time.monotonic() - started) * 1000),
    )


def _raise_if_cancelled(cancel_check: Optional[Callable[[], bool]]) -> None:
    if cancel_check is not None and cancel_check():
        raise LipsyncCancelled("Task cancelled during final render")


def _probe_media_contract(
    path: str,
    *,
    width: int,
    height: int,
    duration_ms: int,
) -> bool:
    """Return whether an intermediate can skip the final video encode."""
    try:
        completed = _run_ffprobe(
            [
                "ffprobe",
                "-v", "error",
                "-of", "json",
                "-show_entries",
                "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,pix_fmt:format=duration",
                path,
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        data = json.loads(completed.stdout)
        streams = data.get("streams", [])
        video = next(item for item in streams if item.get("codec_type") == "video")
        audio = next(item for item in streams if item.get("codec_type") == "audio")
        rate = video.get("r_frame_rate", "0/1").split("/", 1)
        fps = float(rate[0]) / float(rate[1])
        duration = float(data.get("format", {}).get("duration", 0))
        expected_frames = round(duration_ms * 25 / 1000)
        return (
            video.get("codec_name") == "h264"
            and video.get("width") == width
            and video.get("height") == height
            and abs(fps - 25.0) < 0.1
            and int(video.get("nb_frames", -1)) == expected_frames
            and video.get("pix_fmt") == "yuv420p"
            and audio.get("codec_name") == "aac"
            and abs(duration - duration_ms / 1000.0) <= 0.08
        )
    except (
        OSError,
        subprocess.CalledProcessError,
        ValueError,
        ZeroDivisionError,
        StopIteration,
        json.JSONDecodeError,
    ):
        return False


class SentenceInput(BaseModel):
    """单句输入数据。"""
    sentence_id: str
    audio_path: str
    duration_ms: int = Field(gt=0, description="音频时长（毫秒）")


class RenderRequest(BaseModel):
    """视频渲染请求。"""
    sentences: List[SentenceInput] = Field(min_length=1, description="句子列表（至少1句）")
    avatar_video_path: str = Field(description="数字人视频路径")
    output_path: str = Field(description="输出视频路径")

    # 可选配置
    cover_config: Optional[CoverConfig] = Field(default=None, description="封面配置")
    caption_events: Optional[List[CaptionEvent]] = Field(default=None, description="字幕事件列表")
    scenes: Optional[List[Scene]] = Field(default=None, description="场景配置列表")
    storyboard: Optional[List[StoryboardInterval]] = Field(default=None)
    task_id: Optional[int] = Field(default=None)
    canvas_width: int = Field(default=1080, description="画布宽度")
    canvas_height: int = Field(default=1920, description="画布高度")


class RenderResult(BaseModel):
    """渲染结果。"""
    video_path: str
    cover_path: Optional[str] = None
    total_duration_ms: int
    timeline: List[TimelineEntry]


def validate_render_request(request: RenderRequest) -> None:
    """验证渲染请求的输入文件。

    Args:
        request: 渲染请求

    Raises:
        FileNotFoundError: 文件不存在
        ValueError: 总时长超过限制或画布尺寸不符合生产契约
    """
    # Validate canvas dimensions match production contract (1080x1920 only)
    if request.canvas_width != 1080 or request.canvas_height != 1920:
        raise ValueError(
            f"Canvas dimensions ({request.canvas_width}x{request.canvas_height}) do not match production contract (1080x1920)"
        )

    # 验证数字人视频
    avatar_path = Path(request.avatar_video_path)
    if not avatar_path.exists():
        raise FileNotFoundError(f"Avatar video not found: {request.avatar_video_path}")

    # 验证所有音频文件存在
    for sentence in request.sentences:
        audio_path = Path(sentence.audio_path)
        if not audio_path.exists():
            raise FileNotFoundError(f"Audio file not found: {sentence.audio_path} (sentence: {sentence.sentence_id})")

    # 验证总时长不超过 10 分钟 (600,000 ms)
    total_duration_ms = sum(s.duration_ms for s in request.sentences)
    max_duration_ms = 600000  # 10 minutes
    if total_duration_ms > max_duration_ms:
        raise ValueError(
            f"Total sentence duration ({total_duration_ms}ms) exceeds maximum allowed duration ({max_duration_ms}ms)"
        )

    # Probe actual audio durations BEFORE concatenation and reject early if cumulative exceeds limit
    cumulative_actual_duration_ms = 0
    for sentence in request.sentences:
        audio_path = Path(sentence.audio_path)
        audio_info = get_audio_info(audio_path)
        cumulative_actual_duration_ms += audio_info.duration_ms

        # Reject as soon as cumulative actual duration exceeds limit
        if cumulative_actual_duration_ms > max_duration_ms:
            raise ValueError(
                f"Actual cumulative audio duration ({cumulative_actual_duration_ms}ms) exceeds maximum allowed duration ({max_duration_ms}ms)"
            )

    logger.info("Input validation passed")


def cleanup_temp_files(temp_files: List[str]) -> None:
    """清理临时文件。

    Args:
        temp_files: 临时文件路径列表
    """
    for temp_file in temp_files:
        try:
            temp_path = Path(temp_file)
            if temp_path.exists():
                temp_path.unlink()
                logger.debug(f"Cleaned up temp file: {temp_file}")
        except Exception as e:
            logger.warning(f"Failed to cleanup {temp_file}: {e}")


def render_video(
    request: RenderRequest,
    cancel_check: Optional[Callable[[], bool]] = None,
    progress_update: Optional[Callable[[int], None]] = None,
) -> RenderResult:
    """执行完整的视频渲染流水线。

    Args:
        request: 渲染请求

    Returns:
        渲染结果

    Raises:
        FileNotFoundError: 输入文件不存在
        subprocess.CalledProcessError: FFmpeg 执行失败
    """
    logger.info(f"Starting video rendering: {len(request.sentences)} sentences")

    temp_files = []

    try:
        # 步骤 1：验证输入
        logger.info("[1/6] Validating input...")
        validate_render_request(request)

        # 步骤 1b：检查最终输出路径不存在（防止覆盖用户文件）
        output_path_obj = Path(request.output_path)
        if output_path_obj.exists():
            raise FileExistsError(f"Output video already exists: {request.output_path}")

        # 如果有封面配置，检查封面路径也不存在
        if request.cover_config:
            if request.cover_config.cover_type == "video_preview":
                cover_path = output_path_obj.with_name(f"{output_path_obj.stem}_cover.mp4")
            else:
                cover_path = output_path_obj.with_suffix(".jpg")
            if cover_path.exists():
                raise FileExistsError(f"Output cover already exists: {cover_path}")

        # 步骤 2：计算时间轴
        _raise_if_cancelled(cancel_check)
        logger.info("[2/6] Calculating timeline...")
        timeline = calculate_timeline(request.sentences)
        logger.info(f"Timeline calculated: {len(timeline)} entries")

        # 步骤 3：拼接音频
        _raise_if_cancelled(cancel_check)
        logger.info("[3/6] Concatenating audio...")
        audio_files = [Path(s.audio_path) for s in request.sentences]
        output_dir = Path(request.output_path).parent
        output_dir.mkdir(parents=True, exist_ok=True)
        temp_audio_path = output_dir / "temp_audio.wav"
        temp_files.append(str(temp_audio_path))
        audio_result = concatenate_audio(
            audio_files=audio_files,
            output_path=temp_audio_path,
            target_sample_rate=16000,
            target_channels=1,
            crossfade_ms=0,
        )
        if not audio_result.success:
            raise RuntimeError(f"Audio concatenation failed: {audio_result.error}")
        total_duration_ms = audio_result.total_duration_ms
        logger.info(f"Audio concatenated: {temp_audio_path}")

        # Validate actual audio duration does not exceed 10 minutes
        max_duration_ms = 600000
        if total_duration_ms > max_duration_ms:
            raise ValueError(
                f"Actual concatenated audio duration ({total_duration_ms}ms) exceeds maximum allowed duration ({max_duration_ms}ms)"
            )

        # 步骤 4：渲染场景（如果提供场景配置）
        # IMPORTANT: Scenes render on avatar first to maintain layer order: avatar -> scenes -> captions
        logger.info("[4/6] Rendering scenes...")
        if request.storyboard:
            _raise_if_cancelled(cancel_check)
            temp_scene_output = output_dir / "temp_with_storyboard.mp4"
            temp_files.append(str(temp_scene_output))
            scene_result = render_storyboard(
                StoryboardRenderRequest(
                    avatar_video_path=Path(request.avatar_video_path),
                    speech_audio_path=temp_audio_path,
                    output_path=temp_scene_output,
                    intervals=request.storyboard,
                    canvas_width=request.canvas_width,
                    canvas_height=request.canvas_height,
                    cancel_check=cancel_check,
                    expected_duration_ms=request.storyboard[-1].end_ms,
                )
            )
            if not scene_result.success:
                raise RuntimeError(f"Storyboard rendering failed: {scene_result.error}")
            if scene_result.output_path is None:
                raise RuntimeError("Storyboard rendering returned success=True but output_path is None")
            video_after_scenes = str(scene_result.output_path)
            total_duration_ms = request.storyboard[-1].end_ms
        elif request.scenes:
            _raise_if_cancelled(cancel_check)
            temp_scene_output = output_dir / "temp_with_scenes.mp4"
            temp_files.append(str(temp_scene_output))

            scene_request = SceneRenderRequest(
                avatar_video_path=Path(request.avatar_video_path),
                output_path=temp_scene_output,
                scenes=request.scenes,
                timeline=timeline,
                canvas_width=request.canvas_width,
                canvas_height=request.canvas_height
            )
            scene_result = render_scenes(scene_request)
            if not scene_result.success:
                raise RuntimeError(f"Scene rendering failed: {scene_result.error}")
            if scene_result.output_path is None:
                raise RuntimeError("Scene rendering returned success=True but output_path is None")
            video_after_scenes = str(scene_result.output_path)
            logger.info(f"Scenes rendered: {video_after_scenes}")
        else:
            video_after_scenes = request.avatar_video_path
            logger.info("No scenes provided, skipping scene rendering")

        # 步骤 5：渲染字幕（如果提供）
        # Captions render on top of scenes to be the final layer
        logger.info("[5/6] Rendering captions...")
        caption_started = time.monotonic()
        if progress_update is not None:
            progress_update(85)
        if request.caption_events:
            _raise_if_cancelled(cancel_check)
            temp_video_with_captions = str(output_dir / "temp_with_captions.mp4")
            caption_request = CaptionRenderRequest(
                video_path=Path(video_after_scenes),
                output_path=Path(temp_video_with_captions),
                caption_events=request.caption_events,
                video_width=request.canvas_width,
                video_height=request.canvas_height
            )
            result = render_captions(caption_request)
            if not result.success:
                raise RuntimeError(f"Caption rendering failed: {result.error}")
            if result.output_path is None:
                raise RuntimeError("Caption rendering returned success=True but output_path is None")
            temp_files.append(str(result.output_path))
            video_for_mux = str(result.output_path)
            logger.info(f"Captions rendered: {result.output_path}")
        else:
            video_for_mux = video_after_scenes
            logger.info("No captions provided, skipping caption rendering")
        _log_render_timing(request.task_id, "captions", caption_started)

        # 步骤 5b: 将音频与视频复用，并规范化到生产契约
        finalize_started = time.monotonic()
        logger.info("[5b/6] Muxing audio and normalizing output...")
        output_path_obj = Path(request.output_path)
        output_path_obj.parent.mkdir(parents=True, exist_ok=True)

        # 使用 .partial.mp4 作为临时输出，成功后原子替换
        partial_output = output_path_obj.with_suffix(".partial.mp4")
        temp_files.append(str(partial_output))

        # Reuse a conforming intermediate; otherwise normalize to the production contract.
        can_copy_video = _probe_media_contract(
            video_for_mux,
            width=request.canvas_width,
            height=request.canvas_height,
            duration_ms=total_duration_ms,
        )
        mux_cmd = ["ffmpeg", "-y", "-i", video_for_mux]
        if can_copy_video and request.storyboard:
            mux_cmd += [
                "-map", "0:v:0", "-map", "0:a:0",
                "-c:v", "copy", "-c:a", "copy",
            ]
        elif can_copy_video:
            mux_cmd += [
                "-i", str(temp_audio_path),
                "-map", "0:v:0", "-map", "1:a:0",
                "-c:v", "copy", "-c:a", "aac",
            ]
        else:
            if request.storyboard:
                mux_cmd += ["-map", "0:v:0", "-map", "0:a:0"]
            else:
                mux_cmd += ["-i", str(temp_audio_path), "-map", "0:v:0", "-map", "1:a:0"]
            mux_cmd += [
                "-vf", f"scale={request.canvas_width}:{request.canvas_height}:force_original_aspect_ratio=decrease,pad={request.canvas_width}:{request.canvas_height}:(ow-iw)/2:(oh-ih)/2,fps=25,tpad=stop_mode=clone:stop_duration=1",
                "-c:v", "libx264",
                "-pix_fmt", "yuv420p",
                "-c:a", "aac",
            ]
        mux_cmd += [
            "-t", str(total_duration_ms / 1000.0),
            "-shortest",
            "-movflags", "+faststart",
            str(partial_output)
        ]

        _raise_if_cancelled(cancel_check)
        run_checked(mux_cmd)

        # 步骤 5c: 使用 ffprobe 验证输出符合生产契约
        _raise_if_cancelled(cancel_check)
        logger.info("[5c/6] Validating output with ffprobe...")
        if progress_update is not None:
            progress_update(95)
        probe_cmd = [
            "ffprobe",
            "-v", "error",
            "-of", "json",
            "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames,duration:format=duration",
            str(partial_output)
        ]
        probe_result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)

        probe_data = json.loads(probe_result.stdout)
        streams = probe_data.get("streams", [])
        found_stream_types = {s.get("codec_type") for s in streams if s.get("codec_type")}

        # Must have exactly video and audio streams
        if found_stream_types != {"video", "audio"}:
            raise RuntimeError(f"Output validation failed: expected video+audio streams, got {found_stream_types}")

        # Find video and audio streams
        video_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
        audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

        if not video_stream:
            raise RuntimeError("Output validation failed: no video stream found")
        if not audio_stream:
            raise RuntimeError("Output validation failed: no audio stream found")

        try:
            video_stream_duration_s = float(video_stream["duration"])
            audio_stream_duration_s = float(audio_stream["duration"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError("Output validation failed: stream duration missing")
        if not math.isfinite(video_stream_duration_s) or not math.isfinite(
            audio_stream_duration_s
        ):
            raise RuntimeError("Output validation failed: stream duration invalid")
        video_stream_duration_us = round(video_stream_duration_s * 1_000_000)
        audio_stream_duration_us = round(audio_stream_duration_s * 1_000_000)
        if abs(video_stream_duration_us - audio_stream_duration_us) > 120_000:
            raise RuntimeError(
                "Output validation failed: stream duration mismatch "
                f"video={video_stream_duration_s}s audio={audio_stream_duration_s}s"
            )

        # Validate video dimensions
        if video_stream.get("width") != request.canvas_width:
            raise RuntimeError(f"Output validation failed: width {video_stream.get('width')} != {request.canvas_width}")
        if video_stream.get("height") != request.canvas_height:
            raise RuntimeError(f"Output validation failed: height {video_stream.get('height')} != {request.canvas_height}")

        # Validate video codec
        if video_stream.get("codec_name") != "h264":
            raise RuntimeError(f"Output validation failed: video codec {video_stream.get('codec_name')} != h264")

        # Validate audio codec
        if audio_stream.get("codec_name") != "aac":
            raise RuntimeError(f"Output validation failed: audio codec {audio_stream.get('codec_name')} != aac")

        # Validate frame rate is 25 fps
        r_frame_rate = video_stream.get("r_frame_rate", "")
        if "/" in r_frame_rate:
            num, den = r_frame_rate.split("/")
            fps = float(num) / float(den)
        else:
            fps = float(r_frame_rate) if r_frame_rate else 0
        if abs(fps - 25.0) >= 0.1:
            raise RuntimeError(f"Output validation failed: frame rate {fps} != 25fps")

        expected_frames = round(total_duration_ms * 25 / 1000)
        try:
            actual_frames = int(video_stream["nb_frames"])
        except (KeyError, TypeError, ValueError):
            raise RuntimeError("Output validation failed: frame count missing")
        if actual_frames != expected_frames:
            raise RuntimeError(
                "Output validation failed: frame count mismatch "
                f"{actual_frames} != {expected_frames}"
            )

        # Validate duration matches audio within 80ms
        format_duration_s = float(probe_data.get("format", {}).get("duration", 0))
        expected_duration_s = total_duration_ms / 1000.0
        if abs(format_duration_s - expected_duration_s) > 0.08:
            raise RuntimeError(
                f"Output validation failed: duration {format_duration_s}s not within 0.08s of expected {expected_duration_s}s"
            )

        # Validate output fully decodes
        _raise_if_cancelled(cancel_check)
        decode_cmd = ["ffmpeg", "-v", "error", "-i", str(partial_output), "-f", "null", "-"]
        decode_result = subprocess.run(decode_cmd, capture_output=True, text=True)
        if decode_result.returncode != 0 or decode_result.stderr.strip():
            raise RuntimeError(f"Output validation failed: decode error: {decode_result.stderr}")

        logger.info("Output validation passed")
        _log_render_timing(
            request.task_id,
            "finalize_validate",
            finalize_started,
        )

        # 步骤 6：生成封面（如果配置）
        partial_cover_path = None
        final_cover_path = None
        if request.cover_config:
            _raise_if_cancelled(cancel_check)
            logger.info("[6/6] Generating cover...")
            # 确定最终封面路径
            if request.cover_config.cover_type == "video_preview":
                final_cover_path = str(output_path_obj.with_name(f"{output_path_obj.stem}_cover.mp4"))
                partial_cover_path = str(output_path_obj.with_name(f"{output_path_obj.stem}_cover.partial.mp4"))
            else:
                final_cover_path = str(output_path_obj.with_suffix(".jpg"))
                partial_cover_path = str(output_path_obj.with_suffix(".partial.jpg"))

            # 生成到部分路径
            temp_files.append(partial_cover_path)
            generate_cover(
                video_path=str(partial_output),
                output_path=partial_cover_path,
                config=request.cover_config,
                first_sentence_duration_ms=request.sentences[0].duration_ms,
                video_width=request.canvas_width,
                video_height=request.canvas_height
            )
            logger.info(f"Cover generated to partial path: {partial_cover_path}")
        else:
            logger.info("[6/6] No cover config provided, skipping cover generation")

        # 步骤 6b: 所有产物验证成功后再原子发布终稿
        _raise_if_cancelled(cancel_check)
        try:
            partial_output.replace(output_path_obj)
            logger.info(f"Video published: {request.output_path}")

            # 发布封面（如果有）
            if partial_cover_path and final_cover_path:
                Path(partial_cover_path).replace(Path(final_cover_path))
                logger.info(f"Cover published: {final_cover_path}")
        except Exception as publish_error:
            # 发布失败时清理所有新发布的最终产物
            logger.error(f"Publication failed: {publish_error}")
            if output_path_obj.exists():
                output_path_obj.unlink()
            if final_cover_path and Path(final_cover_path).exists():
                Path(final_cover_path).unlink()
            raise

        # 清理临时文件
        cleanup_temp_files(temp_files)

        # 返回结果
        render_result = RenderResult(
            video_path=request.output_path,
            cover_path=final_cover_path,
            total_duration_ms=total_duration_ms,
            timeline=timeline
        )

        logger.info(f"Rendering completed successfully: {request.output_path}")
        return render_result

    except Exception as e:
        logger.error(f"Rendering failed: {e}")
        # 失败时清理临时文件
        cleanup_temp_files(temp_files)
        raise
