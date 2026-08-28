"""Task handlers - explicit capability dispatch dictionary"""
import asyncio
import logging
import tempfile
from time import perf_counter
from pathlib import Path
from typing import Any, Callable, cast

import httpx

from worker.media.ffmpeg import normalize_voice_reference_command, run_checked
from worker.remote_media import (
    download_remote_media,
)

logger = logging.getLogger(__name__)


class HandlerContext:
    """Dependencies injected into each handler"""

    def __init__(
        self,
        task_id: int,
        workspace: Path,
        storage,
        models: dict[str, Any],
        cancel_check: Callable[[], bool],
        backend_client: Any = None,
        worker_id: str | None = None,
        lease_token: str | None = None,
        progress_update: Callable[[int], None] | None = None,
        stage_update: Callable[[str, int], None] | None = None,
    ):
        self.task_id = task_id
        self.workspace = workspace
        self.storage = storage
        self.models = models
        self.cancel_check = cancel_check
        self.backend_client = backend_client
        self.worker_id = worker_id
        self.lease_token = lease_token
        self.progress_update = progress_update or (lambda _value: None)
        self.stage_update = stage_update or (lambda _stage, _progress: None)


async def _download_asset(
    ctx: HandlerContext,
    asset_id: int,
    destination: Path,
) -> Path:
    if ctx.backend_client is None or not ctx.worker_id or not ctx.lease_token:
        raise RuntimeError("lease-scoped asset download requires Worker identity")
    return await ctx.storage.download_asset(
        asset_id,
        destination,
        ctx.backend_client,
        task_id=ctx.task_id,
        worker_id=ctx.worker_id,
        lease_token=ctx.lease_token,
    )


async def _fetch_remote_source(ctx: HandlerContext) -> str:
    if ctx.backend_client is None or not ctx.worker_id or not ctx.lease_token:
        raise RuntimeError("remote ASR requires Worker identity")
    response = await ctx.backend_client.get(
        f"/worker/tasks/{ctx.task_id}/remote-source",
        headers={
            "X-Worker-ID": ctx.worker_id,
            "X-Lease-Token": ctx.lease_token,
        },
    )
    response.raise_for_status()
    value = response.json().get("video_url")
    if not isinstance(value, str):
        raise RuntimeError("remote-source response has no video URL")
    return value


def _extract_remote_audio(video_path: Path, audio_path: Path) -> None:
    run_checked(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-c:a",
            "pcm_s16le",
            str(audio_path),
        ]
    )


def _extract_first_frame(video_path: Path, output_path: Path) -> Path:
    run_checked(
        [
            "ffmpeg",
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            "select=eq(n\\,0)",
            "-vframes",
            "1",
            "-q:v",
            "2",
            str(output_path),
        ]
    )
    return output_path


def _serialize_transcription(result: Any) -> dict[str, Any]:
    segments = [
        {
            "id": seg.id,
            "text": seg.text,
            "start": seg.start,
            "end": seg.end,
            "words": [
                {
                    "word": w.word,
                    "start": w.start,
                    "end": w.end,
                    "probability": w.probability,
                }
                for w in seg.words
            ],
            "avg_logprob": seg.avg_logprob,
        }
        for seg in result.segments
    ]
    return {
        "text": result.text,
        "language": result.language,
        "duration": result.duration,
        "confidence": result.confidence,
        "segments": segments,
    }


async def handle_asr(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """ASR handler - transcribe audio to timestamped text"""
    from worker.capabilities.asr.whisper_adapter import WhisperAdapter

    logger.info(f"ASR handler: task_id={ctx.task_id}")

    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before ASR")

    remote_source = input_data.get("remote_douyin")
    adapter = ctx.models.get("asr")
    if remote_source is not None:
        if not isinstance(remote_source, dict):
            raise ValueError("remote_douyin must be an object")
        if adapter is None:
            raise RuntimeError("remote ASR requires the preloaded Whisper adapter")
        owner_user_id = input_data.get("owner_user_id")
        project_id = input_data.get("project_id")
        if type(owner_user_id) is not int or owner_user_id <= 0:
            raise ValueError("owner_user_id must be a positive integer")
        if type(project_id) is not int or project_id <= 0:
            raise ValueError("project_id must be a positive integer")
        ctx.workspace.mkdir(parents=True, exist_ok=True)
        cleanup_started = None
        stage_timings = dict(input_data.get("timings") or {})
        try:
            with tempfile.TemporaryDirectory(prefix="douyin-", dir=ctx.workspace) as directory:
                workspace = Path(directory)
                video_path = workspace / "source.mp4"
                audio_path = workspace / "source.wav"
                first_frame_path = workspace / "preview.jpg"
                timeout = httpx.Timeout(120.0, connect=10.0)
                async with httpx.AsyncClient(timeout=timeout) as media_client:
                    source_url = await _fetch_remote_source(ctx)
                    download_started = perf_counter()
                    await download_remote_media(
                        media_client,
                        source_url,
                        video_path,
                        cancel_check=ctx.cancel_check,
                    )
                    stage_timings["download_ms"] = round(
                        (perf_counter() - download_started) * 1000
                    )
                if ctx.cancel_check():
                    from worker.capabilities.lipsync.pipeline import LipsyncCancelled
                    raise LipsyncCancelled("Task cancelled after remote download")
                extract_frame = ctx.models.get("extract_first_frame") or _extract_first_frame
                await asyncio.gather(
                    asyncio.to_thread(_extract_remote_audio, video_path, audio_path),
                    asyncio.to_thread(extract_frame, video_path, first_frame_path),
                )
                if not audio_path.is_file() or audio_path.stat().st_size == 0:
                    raise RuntimeError("FFmpeg did not produce remote source audio")
                if not first_frame_path.is_file() or first_frame_path.stat().st_size == 0:
                    raise RuntimeError("FFmpeg did not produce remote source preview")
                if ctx.cancel_check():
                    from worker.capabilities.lipsync.pipeline import LipsyncCancelled
                    raise LipsyncCancelled("Task cancelled after remote audio extraction")
                prefix = (
                    f"outputs/imports/users/{owner_user_id}/projects/{project_id}/"
                    f"tasks/{ctx.task_id}/"
                )
                video_key = prefix + "source.mp4"
                preview_key = prefix + "preview.jpg"
                uploaded_keys: list[str] = []

                async def transcribe():
                    asr_started = perf_counter()
                    result = await asyncio.to_thread(
                        adapter.transcribe,
                        audio_path=audio_path,
                        language=input_data.get("language"),
                        word_timestamps=True,
                    )
                    stage_timings["asr_ms"] = round(
                        (perf_counter() - asr_started) * 1000
                    )
                    return _serialize_transcription(result)

                async def upload(path: Path, key: str, content_type: str):
                    value = await ctx.storage.upload_to_s3(path, key, content_type)
                    uploaded_keys.append(key)
                    return value

                upload_started = perf_counter()
                results = await asyncio.gather(
                    transcribe(),
                    upload(video_path, video_key, "video/mp4"),
                    upload(first_frame_path, preview_key, "image/jpeg"),
                    return_exceptions=True,
                )
                stage_timings["upload_ms"] = round(
                    (perf_counter() - upload_started) * 1000
                )
                failures = [
                    value for value in results if isinstance(value, BaseException)
                ]
                if failures or ctx.cancel_check():
                    await asyncio.gather(
                        *(ctx.storage.delete_from_s3(key) for key in uploaded_keys),
                        return_exceptions=True,
                    )
                    if failures:
                        raise failures[0]
                    from worker.capabilities.lipsync.pipeline import LipsyncCancelled
                    raise LipsyncCancelled("Task cancelled after remote ASR")
                serialized = cast(dict[str, Any], results[0])
                serialized.update(
                    {
                        "source_video_s3_key": video_key,
                        "preview_object_key": preview_key,
                        "source_video_mime_type": "video/mp4",
                        "source_video_size_bytes": video_path.stat().st_size,
                        "source_video_filename": "source.mp4",
                    }
                )
                cleanup_started = perf_counter()
        finally:
            stage_timings["cleanup_ms"] = round(
                (perf_counter() - cleanup_started) * 1000
            ) if cleanup_started is not None else 0
        serialized["timings"] = stage_timings
        return serialized

    # Download audio from the existing owner-scoped asset path.
    asset_id = input_data.get("asset_id")
    if not asset_id:
        raise ValueError("asset_id required for ASR")

    ctx.workspace.mkdir(parents=True, exist_ok=True)
    audio_destination = ctx.workspace / "input_audio.wav"
    audio_path = await _download_asset(ctx, asset_id, audio_destination)

    # Check cancellation after download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled after audio download")

    # Transcribe - use injected adapter if present, otherwise instantiate
    if adapter is None:
        model_size = input_data.get("model_size", "base")
        adapter = WhisperAdapter(model_size=model_size, device="cuda")

    result = await asyncio.to_thread(
        adapter.transcribe,
        audio_path=audio_path,
        language=input_data.get("language"),
        word_timestamps=True,
    )

    return _serialize_transcription(result)


async def handle_rewrite(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Rewrite handler - improve script sentences"""
    from worker.capabilities.copywriting.qwen_adapter import QwenAdapter
    from worker.capabilities.copywriting.schemas import (
        MarketingGenerationRequest,
        RewriteRequest,
    )

    logger.info(f"Rewrite handler: task_id={ctx.task_id}")

    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before rewrite")

    adapter = ctx.models.get("rewrite")
    if adapter is None:
        model_name = input_data.get("model_name", "Qwen/Qwen3-4B")
        adapter = QwenAdapter(model_name=model_name, device="cuda")

    if input_data.get("mode") == "marketing_generation":
        request = MarketingGenerationRequest(
            template=input_data.get("template", ""),
            max_length=input_data.get("max_length", 200),
            product_name=input_data.get("product_name", ""),
            selling_points=input_data.get("selling_points"),
            target_audience=input_data.get("target_audience"),
            promotion=input_data.get("promotion"),
            persona_style=input_data.get("persona_style"),
        )
        result = await asyncio.to_thread(adapter.generate_marketing, request)
        return {
            "generated_text": result.generated_text,
            "confidence": result.confidence,
        }

    # Build request - real fields are sentences, style_prompt, preserve_emotion
    sentences = input_data.get("sentences")
    if not sentences:
        raise ValueError("sentences required for rewrite")

    rewrite_request = RewriteRequest(
        sentences=sentences,
        style_prompt=input_data.get("style_prompt"),
        preserve_emotion=input_data.get("preserve_emotion", False),
    )

    result = await asyncio.to_thread(adapter.rewrite, rewrite_request)

    # Real RewriteResult fields: rewritten_sentences, emotions (list of Emotion enum), confidence
    return {
        "rewritten_sentences": result.rewritten_sentences,
        "emotions": [e.value for e in result.emotions],
        "confidence": result.confidence,
    }



async def _handle_avatar_prepare(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Avatar preparation: validate video quality and extract first frame preview."""
    # Validate required fields
    owner_user_id = input_data.get("owner_user_id")
    asset_id = input_data.get("asset_id")

    if type(owner_user_id) is not int or owner_user_id <= 0:
        raise ValueError("owner_user_id must be a positive integer")
    if type(asset_id) is not int or asset_id <= 0:
        raise ValueError("asset_id must be a positive integer")

    # Check cancellation before download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before avatar preparation download")

    ctx.workspace.mkdir(parents=True, exist_ok=True)
    video_path = ctx.workspace / "input_video.mp4"
    first_frame_path = ctx.workspace / "first_frame.jpg"

    try:
        # Download the authorized asset
        video_path = await _download_asset(ctx, asset_id, video_path)

        # Check cancellation after download
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled after avatar preparation download")

        # Use injected validator or create one
        validator = ctx.models.get("avatar_quality_validator")
        if validator is None:
            from worker.capabilities.avatar.quality import VideoQualityValidator

            validator = VideoQualityValidator()

        # Validate video quality
        quality_result = await asyncio.to_thread(validator.validate, video_path)

        validation_result = {
            "quality": quality_result.quality.value,
            "duration": quality_result.duration,
            "width": quality_result.width,
            "height": quality_result.height,
            "fps": quality_result.fps,
            "total_frames": quality_result.total_frames,
            "is_blurry": quality_result.is_blurry,
            "blur_score": quality_result.blur_score,
            "has_audio": quality_result.has_audio,
            "face_count": quality_result.face_detection.face_count.value,
            "suggestions": [issue.suggestion for issue in quality_result.issues],
        }

        # Check cancellation before first frame extraction
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled before first frame extraction")

        if not quality_result.valid:
            return {
                "valid": False,
                "validation_result": validation_result,
                "preview_object_key": None,
            }

        # Extract first frame
        extract_fn = ctx.models.get("extract_first_frame")
        if extract_fn is not None:
            # Test mode: use injected function
            first_frame_path = extract_fn(video_path, first_frame_path)
        else:
            first_frame_path = await asyncio.to_thread(
                _extract_first_frame, video_path, first_frame_path
            )

        # Check cancellation before upload
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled before preview upload")

        # Upload first frame to preview location
        preview_object_key = f"users/{owner_user_id}/assets/previews/{asset_id}.jpg"
        await ctx.storage.upload_to_s3(
            first_frame_path, preview_object_key, content_type="image/jpeg"
        )

        return {
            "valid": quality_result.valid,
            "validation_result": validation_result,
            "preview_object_key": preview_object_key,
        }

    finally:
        # Cleanup: remove downloaded video and extracted first frame
        if video_path.exists():
            video_path.unlink()
        if first_frame_path.exists():
            first_frame_path.unlink()


async def _handle_material_preview(
    ctx: HandlerContext,
    input_data: dict[str, Any],
) -> dict[str, Any]:
    """Extract a permanent material video's first frame without quality checks."""
    owner_user_id = input_data.get("owner_user_id")
    asset_id = input_data.get("asset_id")
    if type(owner_user_id) is not int or owner_user_id <= 0:
        raise ValueError("owner_user_id must be a positive integer")
    if type(asset_id) is not int or asset_id <= 0:
        raise ValueError("asset_id must be a positive integer")
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before material preview download")

    ctx.workspace.mkdir(parents=True, exist_ok=True)
    video_path = ctx.workspace / "input_video.mp4"
    first_frame_path = ctx.workspace / "first_frame.jpg"
    try:
        video_path = await _download_asset(ctx, asset_id, video_path)
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled after material preview download")
        extract = ctx.models.get("extract_first_frame")
        if extract is None:
            first_frame_path = await asyncio.to_thread(
                _extract_first_frame, video_path, first_frame_path
            )
        else:
            first_frame_path = extract(video_path, first_frame_path)
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled before material preview upload")
        preview_key = f"users/{owner_user_id}/assets/previews/{asset_id}.jpg"
        await ctx.storage.upload_to_s3(
            first_frame_path,
            preview_key,
            content_type="image/jpeg",
        )
        return {
            "valid": True,
            "validation_result": {"media_type": "video"},
            "preview_object_key": preview_key,
        }
    finally:
        if video_path.exists():
            video_path.unlink()
        if first_frame_path.exists():
            first_frame_path.unlink()


async def _handle_voice_prepare(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Voice preparation: validate voice audio quality."""
    # Validate required fields
    owner_user_id = input_data.get("owner_user_id")
    asset_id = input_data.get("asset_id")
    if type(owner_user_id) is not int or owner_user_id <= 0:
        raise ValueError("owner_user_id must be a positive integer")
    if type(asset_id) is not int or asset_id <= 0:
        raise ValueError("asset_id must be a positive integer")

    # Check cancellation before download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before voice preparation download")

    ctx.workspace.mkdir(parents=True, exist_ok=True)
    audio_path = ctx.workspace / "input_voice.wav"

    try:
        # Download the authorized asset
        audio_path = await _download_asset(ctx, asset_id, audio_path)

        # Check cancellation after download
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled after voice preparation download")

        # Use injected validator or create one
        validator = ctx.models.get("voice_validator")
        if validator is None:
            from worker.capabilities.tts.voice_validator import VoiceValidator

            validator = VoiceValidator()

        # Validate voice quality
        validation_result = await asyncio.to_thread(validator.validate, audio_path)

        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled

            raise LipsyncCancelled("Task cancelled after voice validation")

        # Convert validation result to JSON-safe dict
        result_dict = {
            "quality": validation_result.quality.value,
            "duration": validation_result.duration,
            "sample_rate": validation_result.sample_rate,
            "channels": validation_result.channels,
            "has_clipping": validation_result.has_clipping,
            "has_noise": validation_result.has_noise,
            "has_silence": validation_result.has_silence,
            "has_multiple_speakers": validation_result.has_multiple_speakers,
            "snr_db": validation_result.snr_db,
            "error_message": validation_result.error_message,
            "suggestions": validation_result.suggestions,
        }

        actual_text = ""
        if validation_result.valid:
            asr = ctx.models.get("asr")
            if asr is None:
                raise RuntimeError("Whisper adapter is required for voice preparation")
            try:
                transcription = await asyncio.to_thread(
                    asr.transcribe,
                    audio_path=audio_path,
                    language="zh",
                    word_timestamps=False,
                )
            except ValueError as error:
                if str(error) != "未检测到语音":
                    raise
            else:
                actual_text = str(getattr(transcription, "text", "")).strip()
            if not actual_text:
                result_dict["error_message"] = "未检测到清晰人声，请重新录制"
                result_dict["suggestions"] = ["请在安静环境中录制清晰的单人声音"]
                return {"valid": False, "validation_result": result_dict}

        output: dict[str, Any] = {
            "valid": validation_result.valid,
            "validation_result": result_dict,
        }
        if actual_text:
            output["voice_reference_text"] = actual_text
        return output

    finally:
        # Cleanup: remove downloaded audio
        if audio_path.exists():
            audio_path.unlink()


async def handle_tts(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """TTS handler - synthesize speech from text, or prepare voice validation"""
    logger.info(f"TTS handler: task_id={ctx.task_id}")

    # Check for operation-specific branch
    operation = input_data.get("operation")
    if operation == "voice_prepare":
        return await _handle_voice_prepare(ctx, input_data)

    # Legacy TTS synthesis flow
    from worker.capabilities.tts.cosyvoice_adapter import CosyVoiceAdapter
    from worker.capabilities.tts.schemas import SynthesisRequest, VoiceProfile

    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before TTS")

    # Build request
    text = input_data.get("text")
    if not text:
        raise ValueError("text required for TTS")

    # Build voice profile - real fields: voice_id, reference_audio (Path), reference_text, sample_rate, language
    voice_data = input_data.get("voice_profile", {})
    voice_asset_id = input_data.get("voice_asset_id")
    reference_text = input_data.get("voice_reference_text")

    if not voice_asset_id or not reference_text:
        raise ValueError("voice_asset_id and voice_reference_text required for TTS")

    ctx.workspace.mkdir(parents=True, exist_ok=True)

    # Download reference audio
    raw_reference_path = await _download_asset(
        ctx, voice_asset_id, ctx.workspace / "reference_audio.input"
    )
    reference_audio_path = ctx.workspace / "reference_audio.wav"
    await asyncio.to_thread(
        run_checked,
        normalize_voice_reference_command(raw_reference_path, reference_audio_path),
    )

    voice_profile = VoiceProfile(
        voice_id=voice_data.get("voice_id", "default"),
        reference_audio=reference_audio_path,
        reference_text=reference_text,
        sample_rate=24000,
        language=voice_data.get("language", "zh-CN"),
    )

    # Real SynthesisRequest fields: text, voice_profile, emotion, speed, sentence_id, text_version
    synthesis_request = SynthesisRequest(
        text=text,
        voice_profile=voice_profile,
        emotion=input_data.get("emotion", "neutral"),
        speed=input_data.get("speed", 1.0),
        sentence_id=input_data.get("sentence_id"),
        text_version=input_data.get("text_version"),
    )

    # Execute TTS - use injected adapter if present
    adapter = ctx.models.get("tts")
    if adapter is None:
        model_name = input_data.get("model_name", "/models/Fun-CosyVoice3-0.5B-2512")
        cache_dir = ctx.workspace / "tts_cache"
        adapter = CosyVoiceAdapter(model_name=model_name, cache_dir=cache_dir, device="cuda")

    # Check cancellation before synthesis
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before TTS synthesis")

    result = await asyncio.to_thread(adapter.synthesize, synthesis_request)

    # Check cancellation before upload
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before TTS upload")

    # Upload audio
    s3_key = f"outputs/task_{ctx.task_id}/audio.wav"
    audio_url = await ctx.storage.upload_to_s3(
        result.audio_path, s3_key, content_type="audio/wav"
    )

    return {
        "audio_url": audio_url,
        "duration": result.duration,
        "sample_rate": result.sample_rate,
        "cache_key": result.cache_key,
        "from_cache": result.from_cache,
    }



async def handle_avatar(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Avatar handler - preprocess and validate avatar video, or prepare with quality check"""
    logger.info(f"Avatar handler: task_id={ctx.task_id}")

    # Check for operation-specific branch
    operation = input_data.get("operation")
    if operation == "avatar_prepare":
        return await _handle_avatar_prepare(ctx, input_data)
    if operation == "material_preview":
        return await _handle_material_preview(ctx, input_data)

    # Legacy avatar preprocessing flow
    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before avatar preprocessing")

    ctx.workspace.mkdir(parents=True, exist_ok=True)

    # Validate input before importing prepare.py (OpenCV dependency)
    asset_id = input_data.get("asset_id")
    if not asset_id:
        raise ValueError("asset_id required for avatar preprocessing")

    # Download the owned video through the current task lease.
    video_path = ctx.workspace / "input_video.mp4"
    video_path = await _download_asset(ctx, asset_id, video_path)

    # Check cancellation after download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled after avatar download")

    # Use injected adapter if present, otherwise import and instantiate VideoPreprocessor
    adapter = ctx.models.get("avatar")
    if adapter is not None:
        # Injected adapter (test mode) - call directly without importing prepare.py
        config_data = {
            "target_fps": input_data.get("target_fps", 25.0),
            "remove_audio": input_data.get("remove_audio", True),
            "normalize_resolution": input_data.get("normalize_resolution", True),
            "detect_loop_boundary": input_data.get("detect_loop_boundary", True),
            "target_width": input_data.get("target_width"),
            "target_height": input_data.get("target_height"),
        }
        cache_key = input_data.get("cache_key")
        result = await asyncio.to_thread(adapter, video_path, config_data, cache_key)
    else:
        # Production mode - import and use VideoPreprocessor
        from worker.capabilities.avatar.prepare import VideoPreprocessor
        from worker.capabilities.avatar.schemas import PreprocessConfig

        # Build preprocess config
        config = PreprocessConfig(
            target_fps=input_data.get("target_fps", 25.0),
            remove_audio=input_data.get("remove_audio", True),
            detect_loop_boundary=input_data.get("detect_loop_boundary", True),
            normalize_resolution=input_data.get("normalize_resolution", True),
            target_width=input_data.get("target_width"),
            target_height=input_data.get("target_height"),
        )

        # Preprocess
        cache_dir = ctx.workspace / "avatar_cache"
        preprocessor = VideoPreprocessor(cache_dir=cache_dir)
        cache_key = input_data.get("cache_key")

        result = await asyncio.to_thread(preprocessor.preprocess, video_path, config, cache_key)

    # Check for preprocessing failure
    if not result.success:
        raise RuntimeError(f"Avatar preprocessing failed: {result.error_message}")

    # Check cancellation before upload
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before avatar upload")

    # Upload preprocessed video
    s3_key = f"outputs/task_{ctx.task_id}/avatar.mp4"
    video_url = await ctx.storage.upload_to_s3(
        result.output_path, s3_key, content_type="video/mp4"
    )

    # Real PreprocessResult fields include loop_start_frame and loop_end_frame (not loop_boundary_frame)
    return {
        "video_url": video_url,
        "original_fps": result.original_fps,
        "target_fps": result.target_fps,
        "fps_changed": result.fps_changed,
        "audio_removed": result.audio_removed,
        "resolution_changed": result.resolution_changed,
        "loop_start_frame": result.loop_start_frame,
        "loop_end_frame": result.loop_end_frame,
    }



async def handle_lipsync(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Lipsync handler - sync lips to audio"""
    from worker.capabilities.lipsync.pipeline import execute_segmented_lipsync
    from worker.media.ffmpeg import probe_media, run_checked
    import subprocess

    logger.info(f"Lipsync handler: task_id={ctx.task_id}")

    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before lipsync")

    # Prepare workspace
    ctx.workspace.mkdir(parents=True, exist_ok=True)

    # Download audio
    audio_asset_id = input_data.get("audio_asset_id")
    if not audio_asset_id:
        raise ValueError("audio_asset_id required for lipsync")

    audio_path = ctx.workspace / "input_audio.wav"
    await _download_asset(ctx, audio_asset_id, audio_path)

    # Check cancellation after audio download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled after audio download")

    # Download video (avatar asset)
    video_path = ctx.workspace / "input_video.mp4"
    avatar_asset_id = input_data.get("avatar_asset_id")
    if avatar_asset_id:
        await _download_asset(ctx, avatar_asset_id, video_path)
    else:
        raise ValueError("avatar_asset_id required for lipsync")

    # Check cancellation after video download
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled after video download")

    # Normalize media
    normalized_video = ctx.workspace / "normalized_video.mp4"
    normalized_audio = ctx.workspace / "normalized_audio.wav"

    # Normalize video: 25fps, libx264
    run_checked([
        "ffmpeg", "-y", "-i", str(video_path),
        "-r", "25", "-c:v", "libx264", "-preset", "fast", "-an",
        str(normalized_video)
    ], run=subprocess.run)

    # Normalize audio: 16kHz mono PCM
    run_checked([
        "ffmpeg", "-y", "-i", str(audio_path),
        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le",
        str(normalized_audio)
    ], run=subprocess.run)

    # Check cancellation after normalization
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled after media normalization")

    # Probe duration
    audio_probe = probe_media(normalized_audio, run=subprocess.run)
    duration_ms = round(float(audio_probe["format"]["duration"]) * 1000)

    # Execute lipsync with cancellation checks
    output_path = ctx.workspace / "output.mp4"
    result = await asyncio.to_thread(
        execute_segmented_lipsync,
        normalized_video=normalized_video,
        normalized_audio=normalized_audio,
        duration_ms=duration_ms,
        workspace=ctx.workspace / "segments",
        output_path=output_path,
        weights_path=cast(Path, ctx.models.get("lstmsync_weights")),
        hubert_path=cast(Path, ctx.models.get("hubert_model")),
        checkpoints_path=cast(Path, ctx.models.get("checkpoints")),
        runner=ctx.models.get("lstmsync_runner"),
        run=subprocess.run,
        max_segment_ms=60_000,
        cancel_check=ctx.cancel_check,
    )

    # Check cancellation before upload
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before lipsync upload")

    # Upload result
    s3_key = f"outputs/task_{ctx.task_id}/output.mp4"
    video_url = await ctx.storage.upload_to_s3(
        output_path, s3_key, content_type="video/mp4"
    )

    return {
        "video_url": video_url,
        "duration_seconds": duration_ms / 1000,
        "segments": result["segment_count"],
        "checks": result["checks"],
    }


async def handle_render(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Render handler - compose multiple media streams into final video"""
    logger.info(f"Render handler: task_id={ctx.task_id}")

    # Check cancellation before starting
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before render")

    # Use injected render callable if present
    render_callable = ctx.models.get("render")
    if render_callable is not None:
        # Test mode - call injected render directly
        result = await asyncio.to_thread(render_callable, input_data)
        return result

    # Production mode - import and use real render_video
    from worker.media.final_render import render_video, RenderRequest, SentenceInput
    from app.projects.scene_schemas import Scene
    from app.renders.cover_schemas import CoverConfig
    from worker.media.captions import CaptionEvent

    ctx.workspace.mkdir(parents=True, exist_ok=True)

    # Download avatar video
    avatar_asset_id = input_data.get("avatar_asset_id")

    if not avatar_asset_id:
        raise ValueError("avatar_asset_id required for render")

    avatar_path = ctx.workspace / "avatar.mp4"
    avatar_path = await _download_asset(ctx, avatar_asset_id, avatar_path)

    # Download sentence audio files
    sentences_data = input_data.get("sentences", [])
    if not sentences_data:
        raise ValueError("sentences required for render")

    sentence_inputs = []
    for idx, sent_data in enumerate(sentences_data):
        audio_asset_id = sent_data.get("audio_asset_id")
        if not audio_asset_id:
            raise ValueError(f"audio_asset_id required for sentence {idx}")

        # Check cancellation before each download
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled(f"Task cancelled during sentence {idx} download")

        audio_path = ctx.workspace / f"sentence_{idx}.wav"
        audio_path = await _download_asset(ctx, audio_asset_id, audio_path)

        sentence_inputs.append(
            SentenceInput(
                sentence_id=sent_data.get("sentence_id", str(idx)),
                audio_path=str(audio_path),
                duration_ms=sent_data.get("duration_ms", 0),
            )
        )

    # Build render request
    output_path = ctx.workspace / "final_video.mp4"

    # Parse optional fields
    cover_config = None
    if "cover_config" in input_data and input_data["cover_config"]:
        cover_config = CoverConfig(**input_data["cover_config"])

    caption_events = None
    if "caption_events" in input_data and input_data["caption_events"]:
        caption_events = [CaptionEvent(**ce) for ce in input_data["caption_events"]]

    scenes = None
    if "scenes" in input_data and input_data["scenes"]:
        scenes = [Scene(**sc) for sc in input_data["scenes"]]

    render_request = RenderRequest(
        sentences=sentence_inputs,
        avatar_video_path=str(avatar_path),
        output_path=str(output_path),
        cover_config=cover_config,
        caption_events=caption_events,
        scenes=scenes,
        canvas_width=input_data.get("canvas_width", 1080),
        canvas_height=input_data.get("canvas_height", 1920),
    )

    # Check cancellation before render
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before render execution")

    # Execute render with cooperative cancellation at stage boundaries
    result = await asyncio.to_thread(
        render_video, render_request, cancel_check=ctx.cancel_check
    )

    # Check cancellation before upload
    if ctx.cancel_check():
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        raise LipsyncCancelled("Task cancelled before render upload")

    # Upload final video
    s3_key = f"outputs/task_{ctx.task_id}/final_video.mp4"
    video_url = await ctx.storage.upload_to_s3(
        Path(result.video_path), s3_key, content_type="video/mp4"
    )

    # Upload cover if present
    cover_url = None
    if result.cover_path:
        if ctx.cancel_check():
            from worker.capabilities.lipsync.pipeline import LipsyncCancelled
            raise LipsyncCancelled("Task cancelled before cover upload")
        cover_path = Path(result.cover_path)
        cover_ext = cover_path.suffix
        content_type = "image/jpeg" if cover_ext in [".jpg", ".jpeg"] else "video/mp4"
        cover_s3_key = f"outputs/task_{ctx.task_id}/cover{cover_ext}"
        cover_url = await ctx.storage.upload_to_s3(
            cover_path, cover_s3_key, content_type=content_type
        )

    return {
        "video_url": video_url,
        "cover_url": cover_url,
        "duration_ms": result.total_duration_ms,
        "timeline": [
            {
                "sentence_id": entry.sentence_id,
                "start_ms": entry.start_ms,
                "end_ms": entry.end_ms,
                "duration_ms": entry.duration_ms,
            }
            for entry in result.timeline
        ],
    }



async def handle_video_generation(ctx: HandlerContext, input_data: dict[str, Any]) -> dict[str, Any]:
    """Video generation handler - complete ASR-to-render pipeline."""
    from worker.generation import run_generation

    return await run_generation(ctx, input_data)


# Explicit handler dictionary - no reflection, no dynamic discovery
HANDLERS = {
    "asr": handle_asr,
    "rewrite": handle_rewrite,
    "tts": handle_tts,
    "avatar": handle_avatar,
    "lipsync": handle_lipsync,
    "render": handle_render,
    "video_generation": handle_video_generation,
}
