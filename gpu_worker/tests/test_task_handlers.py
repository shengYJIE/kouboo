"""Task handler tests - exact real adapter schemas"""
import asyncio
import json
import pytest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock

import httpx

from worker.task_handlers import HANDLERS, HandlerContext


class TestHandlerDictionary:
    """Handler dictionary is explicit and complete"""

    def test_handlers_is_plain_dict(self):
        """HANDLERS is a plain dict, not a class or registry"""
        assert isinstance(HANDLERS, dict)
        assert type(HANDLERS) is dict

    def test_handlers_has_required_capabilities(self):
        """HANDLERS includes all required capability keys"""
        required = {"asr", "rewrite", "tts", "avatar", "lipsync", "render", "video_generation"}
        assert set(HANDLERS.keys()) == required

    def test_all_handlers_are_coroutines(self):
        """All handler values are async functions"""
        import inspect
        for name, handler in HANDLERS.items():
            assert inspect.iscoroutinefunction(handler), f"{name} handler must be async"

    def test_handlers_accept_context_and_input_data(self):
        """All handlers accept (ctx: HandlerContext, input_data: dict) signature"""
        import inspect
        for name, handler in HANDLERS.items():
            sig = inspect.signature(handler)
            params = list(sig.parameters.keys())
            assert len(params) == 2, f"{name} handler must accept exactly 2 params"
            assert params[0] == "ctx", f"{name} first param must be 'ctx'"
            assert params[1] == "input_data", f"{name} second param must be 'input_data'"


class TestHandlerContext:
    """HandlerContext provides injected dependencies"""

    def test_handler_context_has_required_fields(self):
        """HandlerContext exposes task_id, workspace, storage, models, cancel_check"""
        fake_storage = Mock()
        fake_models = {"lstmsync_runner": Mock()}
        fake_cancel_check = Mock(return_value=False)

        ctx = HandlerContext(
            task_id=42,
            workspace=Path("/tmp/task_42"),
            storage=fake_storage,
            models=fake_models,
            cancel_check=fake_cancel_check,
        )

        assert ctx.task_id == 42
        assert ctx.workspace == Path("/tmp/task_42")
        assert ctx.storage is fake_storage
        assert ctx.models is fake_models
        assert ctx.cancel_check is fake_cancel_check

    def test_handler_context_accepts_stage_updates(self):
        updates = []
        ctx = HandlerContext(
            task_id=42,
            workspace=Path("/tmp/task_42"),
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
            stage_update=lambda stage, progress: updates.append((stage, progress)),
        )

        ctx.stage_update("speech", 25)

        assert updates == [("speech", 25)]


class TestASRHandler:
    """ASR handler uses real WhisperAdapter schema"""

    @pytest.mark.asyncio
    async def test_remote_asr_does_not_repeat_resolution_after_403(
        self, tmp_path, monkeypatch
    ):
        from worker import task_handlers
        from worker.capabilities.asr.whisper_adapter import (
            Segment,
            TranscriptionResult,
        )
        from worker.remote_media import RemoteMediaHTTPError

        adapter = Mock()
        adapter.transcribe.return_value = TranscriptionResult(
            text="真实文案",
            language="zh",
            segments=[Segment(id=0, text="真实文案", start=0.0, end=1.0, words=[], avg_logprob=-0.1)],
            duration=1.0,
            confidence=0.9,
        )
        responses = [
            Mock(json=lambda: {"video_url": "https://cdn.example/old.mp4"}),
            Mock(json=lambda: {"video_url": "https://cdn.example/new.mp4"}),
        ]
        backend = AsyncMock()
        backend.get.side_effect = responses
        download = AsyncMock(side_effect=[RemoteMediaHTTPError(403), 100])
        monkeypatch.setattr(task_handlers, "download_remote_media", download)

        def extract(_video, audio):
            audio.write_bytes(b"wav")

        monkeypatch.setattr(task_handlers, "_extract_remote_audio", extract)
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={"asr": adapter},
            cancel_check=lambda: False,
            backend_client=backend,
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(RemoteMediaHTTPError):
            await HANDLERS["asr"](
                ctx,
                {
                    "owner_user_id": 5,
                    "project_id": 31,
                    "language": "zh",
                    "remote_douyin": {
                        "canonical_url": "https://www.douyin.com/video/7123",
                        "video_id": "7123",
                    },
                },
            )

        assert backend.get.await_count == 1
        assert download.await_count == 1
        adapter.transcribe.assert_not_called()
        assert not list(ctx.workspace.glob("douyin-*"))

    @pytest.mark.asyncio
    async def test_remote_asr_cleans_temporary_media_on_failure(
        self, tmp_path, monkeypatch
    ):
        from worker import task_handlers
        from worker.remote_media import RemoteMediaHTTPError

        backend = AsyncMock()
        backend.get.return_value = Mock(
            json=lambda: {"video_url": "https://cdn.example/source.mp4"}
        )
        temporary_directories = []

        async def download(_client, _url, destination, **_kwargs):
            temporary_directories.append(destination.parent)
            destination.write_bytes(b"video")
            raise RemoteMediaHTTPError(500)

        monkeypatch.setattr(task_handlers, "download_remote_media", download)
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={"asr": Mock()},
            cancel_check=lambda: False,
            backend_client=backend,
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(RemoteMediaHTTPError):
            await HANDLERS["asr"](
                ctx,
                {
                    "owner_user_id": 5,
                    "project_id": 31,
                    "remote_douyin": {
                        "canonical_url": "https://www.douyin.com/video/7123",
                        "video_id": "7123",
                    }
                },
            )

        assert temporary_directories
        assert not temporary_directories[0].exists()

    @pytest.mark.asyncio
    async def test_remote_asr_cleans_temporary_media_on_cancellation(
        self, tmp_path, monkeypatch
    ):
        from worker import task_handlers

        backend = AsyncMock()
        backend.get.return_value = Mock(
            json=lambda: {"video_url": "https://cdn.example/source.mp4"}
        )
        temporary_directories = []

        async def download(_client, _url, destination, **_kwargs):
            temporary_directories.append(destination.parent)
            destination.write_bytes(b"video")
            raise asyncio.CancelledError()

        monkeypatch.setattr(task_handlers, "download_remote_media", download)
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={"asr": Mock()},
            cancel_check=lambda: False,
            backend_client=backend,
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(asyncio.CancelledError):
            await HANDLERS["asr"](
                ctx,
                {
                    "owner_user_id": 5,
                    "project_id": 31,
                    "remote_douyin": {
                        "canonical_url": "https://www.douyin.com/video/7123",
                        "video_id": "7123",
                    }
                },
            )

        assert temporary_directories
        assert not temporary_directories[0].exists()

    @pytest.mark.asyncio
    async def test_asr_handler_requires_asset_id(self, tmp_path):
        """ASR handler accepts only a backend-owned asset ID."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="asset_id"):
            await HANDLERS["asr"](ctx, {})

    @pytest.mark.asyncio
    async def test_asr_handler_calls_injected_adapter(self, tmp_path):
        """ASR handler uses injected adapter with real TranscriptionResult schema"""
        from worker.capabilities.asr.whisper_adapter import TranscriptionResult, Segment, Word

        fake_storage = AsyncMock()
        audio_path = tmp_path / "audio.wav"
        audio_path.write_text("fake audio")
        fake_storage.download_asset = AsyncMock(return_value=audio_path)

        # Real TranscriptionResult schema
        fake_result = TranscriptionResult(
            text="Hello world",
            language="en",
            segments=[
                Segment(
                    id=0,
                    text="Hello world",
                    start=0.0,
                    end=1.5,
                    words=[
                        Word(word="Hello", start=0.0, end=0.5, probability=0.95),
                        Word(word="world", start=0.6, end=1.5, probability=0.92),
                    ],
                    avg_logprob=-0.3,
                )
            ],
            duration=1.5,
            confidence=0.93,
        )

        fake_adapter = Mock()
        fake_adapter.transcribe = Mock(return_value=fake_result)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"asr": fake_adapter},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["asr"](ctx, {"asset_id": 7})

        fake_storage.download_asset.assert_awaited_once()
        fake_adapter.transcribe.assert_called_once()

        assert result["text"] == "Hello world"
        assert result["language"] == "en"
        assert result["duration"] == 1.5
        assert result["confidence"] == 0.93
        assert len(result["segments"]) == 1
        assert len(result["segments"][0]["words"]) == 2

        json.dumps(result)


class TestRewriteHandler:
    """Rewrite handler uses real RewriteRequest/RewriteResult schemas"""

    @pytest.mark.asyncio
    async def test_rewrite_handler_requires_sentences(self, tmp_path):
        """Rewrite handler fails fast when sentences is missing"""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="sentences"):
            await HANDLERS["rewrite"](ctx, {})

    @pytest.mark.asyncio
    async def test_rewrite_handler_calls_injected_adapter(self, tmp_path):
        """Rewrite handler uses real RewriteRequest and RewriteResult schemas"""
        from worker.capabilities.copywriting.schemas import RewriteResult, Emotion

        # Real RewriteResult fields: rewritten_sentences, emotions (list of Emotion), confidence
        fake_result = RewriteResult(
            rewritten_sentences=["This is rewritten text."],
            emotions=[Emotion.NEUTRAL],
            confidence=0.85,
        )

        fake_adapter = Mock()
        fake_adapter.rewrite = Mock(return_value=fake_result)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={"rewrite": fake_adapter},
            cancel_check=lambda: False,
        )

        result = await HANDLERS["rewrite"](ctx, {"sentences": ["Original text here."]})

        fake_adapter.rewrite.assert_called_once()
        call_args = fake_adapter.rewrite.call_args[0][0]
        assert call_args.sentences == ["Original text here."]
        assert call_args.style_prompt is None
        assert call_args.preserve_emotion is False

        assert result["rewritten_sentences"] == ["This is rewritten text."]
        assert result["emotions"] == ["neutral"]
        assert result["confidence"] == 0.85

        json.dumps(result)


class TestTTSHandler:
    """TTS handler uses real VoiceProfile and SynthesisRequest schemas"""

    @pytest.mark.asyncio
    async def test_tts_handler_requires_text(self, tmp_path):
        """TTS handler fails fast when text is missing"""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="text"):
            await HANDLERS["tts"](ctx, {})

    @pytest.mark.asyncio
    async def test_tts_handler_requires_voice_profile_reference(self, tmp_path):
        """TTS handler requires a voice asset ID and reference text."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="voice_asset_id and voice_reference_text"):
            await HANDLERS["tts"](ctx, {"text": "Hello"})

    @pytest.mark.asyncio
    async def test_tts_handler_calls_injected_adapter(self, tmp_path, monkeypatch):
        """TTS handler uses real VoiceProfile and SynthesisRequest schemas"""
        from worker.capabilities.tts.schemas import SynthesisResult

        audio_path = tmp_path / "synthesized.wav"
        audio_path.write_text("fake wav")

        # Real SynthesisResult schema
        fake_result = SynthesisResult(
            audio_path=audio_path,
            duration=3.5,
            sample_rate=16000,
            cache_key="abc123",
            from_cache=False,
        )

        fake_adapter = Mock()
        fake_adapter.synthesize = Mock(return_value=fake_result)

        ref_audio_path = tmp_path / "ref.wav"
        ref_audio_path.write_text("ref audio")

        fake_storage = AsyncMock()
        fake_storage.download_asset = AsyncMock(return_value=ref_audio_path)
        fake_storage.upload_to_s3 = AsyncMock(return_value="https://s3.example.com/audio.wav")
        commands = []

        def fake_run_checked(command):
            commands.append(command)
            Path(command[-1]).write_text("normalized reference")

        monkeypatch.setattr("worker.task_handlers.run_checked", fake_run_checked, raising=False)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"tts": fake_adapter},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["tts"](ctx, {
            "text": "Hello world",
            "voice_asset_id": 8,
            "voice_reference_text": "Reference text here",
            "voice_profile": {
                "voice_id": "voice1",
                "sample_rate": 22050,
                "language": "en-US",
            },
            "emotion": "happy",
            "speed": 1.2,
        })

        fake_adapter.synthesize.assert_called_once()
        call_args = fake_adapter.synthesize.call_args[0][0]
        assert call_args.text == "Hello world"
        assert call_args.voice_profile.voice_id == "voice1"
        assert call_args.voice_profile.reference_text == "Reference text here"
        assert call_args.voice_profile.reference_audio.name == "reference_audio.wav"
        assert call_args.voice_profile.sample_rate == 24000
        assert call_args.voice_profile.language == "en-US"
        assert call_args.emotion == "happy"
        assert call_args.speed == 1.2
        assert commands[0][-3:] == ["-c:a", "pcm_s16le", str(call_args.voice_profile.reference_audio)]

        fake_storage.upload_to_s3.assert_awaited_once()

        assert result["audio_url"] == "https://s3.example.com/audio.wav"
        assert result["duration"] == 3.5
        assert result["sample_rate"] == 16000

        json.dumps(result)


class TestAvatarHandler:
    """Avatar handler uses real PreprocessResult schema"""

    @pytest.mark.asyncio
    async def test_avatar_handler_requires_asset_id(self, tmp_path):
        """Avatar handler accepts only a backend-owned asset ID."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="asset_id"):
            await HANDLERS["avatar"](ctx, {})

    @pytest.mark.asyncio
    async def test_avatar_handler_calls_injected_adapter(self, tmp_path):
        """Avatar handler uses injected adapter with real PreprocessResult schema"""
        from worker.capabilities.avatar.schemas import PreprocessResult

        video_path = tmp_path / "video.mp4"
        video_path.write_text("fake video")

        output_path = tmp_path / "preprocessed.mp4"
        output_path.write_text("fake preprocessed")

        # Real PreprocessResult fields: loop_start_frame and loop_end_frame (not loop_boundary_frame)
        fake_result = PreprocessResult(
            success=True,
            output_path=output_path,
            original_fps=30.0,
            target_fps=25.0,
            fps_changed=True,
            audio_removed=True,
            resolution_changed=False,
            loop_start_frame=10,
            loop_end_frame=250,
        )

        fake_adapter = Mock(return_value=fake_result)

        fake_storage = AsyncMock()
        fake_storage.download_asset = AsyncMock(return_value=video_path)
        fake_storage.upload_to_s3 = AsyncMock(return_value="https://s3.example.com/avatar.mp4")

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"avatar": fake_adapter},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["avatar"](ctx, {"asset_id": 9})

        fake_adapter.assert_called_once()
        fake_storage.upload_to_s3.assert_awaited_once()

        assert result["video_url"] == "https://s3.example.com/avatar.mp4"
        assert result["original_fps"] == 30.0
        assert result["target_fps"] == 25.0
        assert result["fps_changed"] is True
        assert result["audio_removed"] is True
        assert result["loop_start_frame"] == 10
        assert result["loop_end_frame"] == 250

        json.dumps(result)


class TestRenderHandler:
    """Render handler uses real RenderRequest and RenderResult schemas"""

    @pytest.mark.asyncio
    async def test_render_handler_requires_avatar_video(self, tmp_path):
        """Render handler fails fast when avatar video is missing"""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="avatar_asset_id"):
            await HANDLERS["render"](ctx, {})

    @pytest.mark.asyncio
    async def test_render_handler_requires_sentences(self, tmp_path):
        """Render handler fails fast when sentences is missing"""
        fake_storage = AsyncMock()
        avatar_path = tmp_path / "avatar.mp4"
        avatar_path.write_text("fake avatar")
        fake_storage.download_asset = AsyncMock(return_value=avatar_path)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(ValueError, match="sentences"):
            await HANDLERS["render"](ctx, {"avatar_asset_id": 9})

    @pytest.mark.asyncio
    async def test_render_handler_calls_injected_callable(self, tmp_path):
        """Render handler uses injected render callable"""
        fake_render_result = {
            "video_url": "https://s3.example.com/final.mp4",
            "cover_url": None,
            "duration_ms": 5000,
            "timeline": [
                {"sentence_id": "0", "start_ms": 0, "end_ms": 5000, "duration_ms": 5000}
            ],
        }

        fake_render = Mock(return_value=fake_render_result)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={"render": fake_render},
            cancel_check=lambda: False,
        )

        input_data = {
            "avatar_video_url": "https://example.com/avatar.mp4",
            "sentences": [{"audio_url": "https://example.com/audio.wav", "duration_ms": 5000}],
        }

        result = await HANDLERS["render"](ctx, input_data)

        fake_render.assert_called_once_with(input_data)

        assert result["video_url"] == "https://s3.example.com/final.mp4"
        assert result["duration_ms"] == 5000

        json.dumps(result)

    @pytest.mark.asyncio
    async def test_render_checks_cancellation_before_cover_upload(
        self, tmp_path, monkeypatch
    ):
        """A lost lease after video upload prevents the cover upload."""
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        import worker.media.final_render as render_module

        avatar_path = tmp_path / "avatar.mp4"
        avatar_path.write_text("avatar")
        audio_path = tmp_path / "audio.wav"
        audio_path.write_text("audio")
        video_path = tmp_path / "final.mp4"
        video_path.write_text("video")
        cover_path = tmp_path / "cover.jpg"
        cover_path.write_text("cover")

        fake_storage = AsyncMock()
        fake_storage.download_asset = AsyncMock(
            side_effect=[avatar_path, audio_path]
        )
        fake_storage.upload_to_s3 = AsyncMock(
            return_value="https://s3.example.com/artifact"
        )
        monkeypatch.setattr(
            render_module,
            "render_video",
            Mock(
                return_value=SimpleNamespace(
                    video_path=str(video_path),
                    cover_path=str(cover_path),
                    total_duration_ms=1000,
                    timeline=[
                        SimpleNamespace(
                            sentence_id="0",
                            start_ms=0,
                            end_ms=1000,
                            duration_ms=1000,
                        )
                    ],
                )
            ),
        )
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={},
            cancel_check=lambda: fake_storage.upload_to_s3.await_count == 1,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(LipsyncCancelled):
            await HANDLERS["render"](
                ctx,
                {
                    "avatar_asset_id": 9,
                    "sentences": [
                        {
                            "audio_asset_id": 10,
                            "duration_ms": 1000,
                        }
                    ],
                },
            )

        fake_storage.upload_to_s3.assert_awaited_once()


class TestStorageClient:
    """Storage failures and uploads preserve lease safety."""

    @pytest.mark.asyncio
    async def test_download_error_does_not_expose_presigned_query(self, tmp_path):
        from worker.storage import StorageClient

        secret = "secret-signature"
        client = StorageClient("http://s3", "key", "secret", "bucket")
        http_client = httpx.AsyncClient(
            transport=httpx.MockTransport(lambda _: httpx.Response(403))
        )
        try:
            with pytest.raises(RuntimeError) as exc_info:
                await client.download_from_url(
                    f"https://oss.example/input.mp4?X-Amz-Signature={secret}",
                    tmp_path / "input.mp4",
                    http_client=http_client,
                )
        finally:
            await http_client.aclose()

        assert secret not in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_upload_is_async(self, tmp_path):
        from worker.storage import StorageClient

        local_path = tmp_path / "artifact.bin"
        local_path.write_bytes(b"artifact")
        client = StorageClient("http://s3", "key", "secret", "bucket")
        client._s3_client = Mock()
        client._s3_client.generate_presigned_url.return_value = (
            "https://oss.example/artifact"
        )

        result = await client.upload_to_s3(local_path, "outputs/artifact.bin")

        assert result == "https://oss.example/artifact"
        client._s3_client.put_object.assert_called_once()

    @pytest.mark.asyncio
    async def test_delete_is_async(self):
        from worker.storage import StorageClient

        client = StorageClient("http://s3", "key", "secret", "bucket")
        client._s3_client = Mock()

        await client.delete_from_s3("outputs/import/source.mp4")

        client._s3_client.delete_object.assert_called_once_with(
            Bucket="bucket",
            Key="outputs/import/source.mp4",
        )


class TestLipsyncHandler:
    """Lipsync handler validates inputs"""

    @pytest.mark.asyncio
    async def test_lipsync_handler_requires_audio_asset_id(self, tmp_path):
        """Lipsync handler requires an owned audio asset ID."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="audio_asset_id"):
            await HANDLERS["lipsync"](ctx, {})

    @pytest.mark.asyncio
    async def test_lipsync_handler_requires_avatar_asset_id(self, tmp_path):
        """Lipsync handler fails fast when avatar_asset_id is missing"""
        fake_storage = AsyncMock()
        audio_path = tmp_path / "audio.wav"
        audio_path.write_text("fake audio")
        fake_storage.download_asset = AsyncMock(return_value=audio_path)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(ValueError, match="avatar_asset_id"):
            await HANDLERS["lipsync"](ctx, {"audio_asset_id": 7})


class TestAvatarPrepareHandler:
    """avatar_prepare validates avatar video and extracts first frame."""

    @pytest.mark.asyncio
    async def test_avatar_prepare_validates_owner_user_id(self, tmp_path):
        """avatar_prepare requires positive integer owner_user_id."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="owner_user_id"):
            await HANDLERS["avatar"](ctx, {"operation": "avatar_prepare", "asset_id": 7})

    @pytest.mark.asyncio
    async def test_avatar_prepare_validates_asset_id(self, tmp_path):
        """avatar_prepare requires positive integer asset_id."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="asset_id"):
            await HANDLERS["avatar"](ctx, {"operation": "avatar_prepare", "owner_user_id": 5})

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "owner_user_id,asset_id",
        [(True, 7), (5, True)],
    )
    async def test_avatar_prepare_rejects_boolean_ids(
        self, tmp_path, owner_user_id, asset_id
    ):
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=AsyncMock(),
            models={},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(ValueError):
            await HANDLERS["avatar"](
                ctx,
                {
                    "operation": "avatar_prepare",
                    "owner_user_id": owner_user_id,
                    "asset_id": asset_id,
                },
            )

    @pytest.mark.asyncio
    async def test_avatar_prepare_returns_validation_result(self, tmp_path):
        """avatar_prepare returns valid, validation_result, and preview_object_key."""
        from worker.capabilities.avatar.schemas import VideoQualityResult, VideoQuality, FaceDetectionResult, FaceCount

        video_path = tmp_path / "input_video.mp4"
        video_path.write_text("fake video")

        first_frame_path = tmp_path / "first_frame.jpg"
        first_frame_path.write_text("fake jpeg")

        fake_quality_result = VideoQualityResult(
            valid=True,
            quality=VideoQuality.EXCELLENT,
            duration=5.0,
            width=1080,
            height=1920,
            fps=25.0,
            total_frames=125,
            face_detection=FaceDetectionResult(
                face_count=FaceCount.SINGLE,
                bounding_boxes=[(100, 100, 300, 300)],
                confidences=[0.95],
            ),
            is_blurry=False,
            has_audio=True,
            issues=[],
        )

        fake_validator = Mock()
        fake_validator.validate = Mock(return_value=fake_quality_result)

        fake_storage = AsyncMock()
        fake_storage.download_asset = AsyncMock(return_value=video_path)
        fake_storage.upload_to_s3 = AsyncMock(return_value="https://s3.example.com/preview.jpg")

        extract_first_frame_mock = Mock(return_value=first_frame_path)

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"avatar_quality_validator": fake_validator, "extract_first_frame": extract_first_frame_mock},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["avatar"](ctx, {
            "operation": "avatar_prepare",
            "owner_user_id": 5,
            "asset_id": 7,
        })

        assert result["valid"] is True
        assert result["validation_result"]["quality"] == "excellent"
        assert result["validation_result"]["duration"] == 5.0
        assert result["validation_result"]["width"] == 1080
        assert result["validation_result"]["height"] == 1920
        assert result["preview_object_key"] == "users/5/assets/previews/7.jpg"

        fake_storage.download_asset.assert_awaited_once()
        fake_validator.validate.assert_called_once()
        extract_first_frame_mock.assert_called_once()
        fake_storage.upload_to_s3.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_material_preview_extracts_first_frame_without_quality_check(
        self, tmp_path
    ):
        video_path = tmp_path / "task_42" / "input_video.mp4"
        frame_path = tmp_path / "task_42" / "first_frame.jpg"

        async def download(_asset_id, destination, *_args, **_kwargs):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"video")
            return destination

        def extract(_video, destination):
            destination.write_bytes(b"jpeg")
            return destination

        storage = AsyncMock()
        storage.download_asset = download
        validator = Mock()
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={
                "avatar_quality_validator": validator,
                "extract_first_frame": extract,
            },
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["avatar"](
            ctx,
            {
                "operation": "material_preview",
                "owner_user_id": 5,
                "asset_id": 7,
            },
        )

        assert result == {
            "valid": True,
            "validation_result": {"media_type": "video"},
            "preview_object_key": "users/5/assets/previews/7.jpg",
        }
        validator.validate.assert_not_called()
        storage.upload_to_s3.assert_awaited_once_with(
            frame_path,
            "users/5/assets/previews/7.jpg",
            content_type="image/jpeg",
        )
        assert not video_path.exists()
        assert not frame_path.exists()

    @pytest.mark.asyncio
    async def test_avatar_prepare_returns_quality_failure_without_preview(self, tmp_path):
        from worker.capabilities.avatar.schemas import (
            FaceCount,
            FaceDetectionResult,
            IssueType,
            QualityIssue,
            VideoQuality,
            VideoQualityResult,
        )

        video_path = tmp_path / "input_video.mp4"
        video_path.write_text("invalid avatar")
        quality_result = VideoQualityResult(
            valid=False,
            quality=VideoQuality.REJECTED,
            duration=2.0,
            width=320,
            height=240,
            fps=25.0,
            total_frames=50,
            face_detection=FaceDetectionResult(
                face_count=FaceCount.NONE,
                bounding_boxes=[],
                confidences=[],
            ),
            is_blurry=True,
            blur_score=2.5,
            issues=[
                QualityIssue(
                    issue_type=IssueType.NO_FACE,
                    severity="critical",
                    description="未检测到人脸",
                    suggestion="确保视频中有清晰可见的人脸",
                )
            ],
        )
        validator = Mock()
        validator.validate.return_value = quality_result
        extract = Mock()
        storage = AsyncMock()
        storage.download_asset.return_value = video_path
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={
                "avatar_quality_validator": validator,
                "extract_first_frame": extract,
            },
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["avatar"](
            ctx,
            {
                "operation": "avatar_prepare",
                "owner_user_id": 5,
                "asset_id": 7,
            },
        )

        assert result["valid"] is False
        assert result["preview_object_key"] is None
        assert result["validation_result"]["blur_score"] == 2.5
        assert result["validation_result"]["suggestions"] == [
            "确保视频中有清晰可见的人脸"
        ]
        extract.assert_not_called()
        storage.upload_to_s3.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_avatar_prepare_checks_cancellation_before_download(self, tmp_path):
        """avatar_prepare checks cancellation before download."""
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: True,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(LipsyncCancelled):
            await HANDLERS["avatar"](ctx, {
                "operation": "avatar_prepare",
                "owner_user_id": 5,
                "asset_id": 7,
            })

    @pytest.mark.asyncio
    async def test_avatar_prepare_cleans_up_downloaded_video(self, tmp_path):
        """avatar_prepare removes downloaded video after processing."""
        from worker.capabilities.avatar.schemas import VideoQualityResult, VideoQuality, FaceDetectionResult, FaceCount

        video_path = tmp_path / "task_42" / "input_video.mp4"
        video_path.parent.mkdir(parents=True, exist_ok=True)

        fake_quality_result = VideoQualityResult(
            valid=True,
            quality=VideoQuality.EXCELLENT,
            duration=5.0,
            width=1080,
            height=1920,
            fps=25.0,
            total_frames=125,
            face_detection=FaceDetectionResult(
                face_count=FaceCount.SINGLE,
                bounding_boxes=[(100, 100, 300, 300)],
                confidences=[0.95],
            ),
            is_blurry=False,
            has_audio=True,
            issues=[],
        )

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.write_text("fake video")
            return destination

        fake_validator = Mock()
        fake_validator.validate = Mock(return_value=fake_quality_result)

        first_frame_path = tmp_path / "task_42" / "first_frame.jpg"

        def fake_extract_first_frame(video_path, output_path):
            output_path.write_text("fake jpeg")
            return output_path

        fake_storage = AsyncMock()
        fake_storage.download_asset = fake_download
        fake_storage.upload_to_s3 = AsyncMock(return_value="https://s3.example.com/preview.jpg")

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={
                "avatar_quality_validator": fake_validator,
                "extract_first_frame": fake_extract_first_frame,
            },
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        await HANDLERS["avatar"](ctx, {
            "operation": "avatar_prepare",
            "owner_user_id": 5,
            "asset_id": 7,
        })

        # Verify cleanup: input_video.mp4 and first_frame.jpg should not exist
        assert not video_path.exists(), "Downloaded video should be cleaned up"
        assert not first_frame_path.exists(), "First frame should be cleaned up"

    @pytest.mark.asyncio
    async def test_avatar_prepare_cancels_before_upload_and_cleans_up(self, tmp_path):
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled

        video_path = tmp_path / "task_42" / "input_video.mp4"
        first_frame_path = tmp_path / "task_42" / "first_frame.jpg"

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("fake video")
            return destination

        def fake_extract(_video_path, output_path):
            output_path.write_text("fake jpeg")
            return output_path

        validator = Mock()
        validator.validate.return_value = SimpleNamespace(
            valid=True,
            quality=SimpleNamespace(value="excellent"),
            duration=5.0,
            width=1080,
            height=1920,
            fps=25.0,
            total_frames=125,
            is_blurry=False,
            blur_score=100.0,
            has_audio=True,
            face_detection=SimpleNamespace(
                face_count=SimpleNamespace(value="single")
            ),
            issues=[],
        )
        storage = AsyncMock()
        storage.download_asset = fake_download
        cancellation = iter((False, False, False, True))
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={
                "avatar_quality_validator": validator,
                "extract_first_frame": fake_extract,
            },
            cancel_check=lambda: next(cancellation),
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(LipsyncCancelled):
            await HANDLERS["avatar"](
                ctx,
                {
                    "operation": "avatar_prepare",
                    "owner_user_id": 5,
                    "asset_id": 7,
                },
            )

        storage.upload_to_s3.assert_not_awaited()
        assert not video_path.exists()
        assert not first_frame_path.exists()


class TestVoicePrepareHandler:
    """voice_prepare validates voice audio."""

    @pytest.mark.asyncio
    async def test_voice_prepare_uses_actual_transcription_without_matching_prompt(self, tmp_path):
        from worker.capabilities.tts.schemas import AudioQuality, VoiceValidationResult

        audio_path = tmp_path / "task_42" / "input_voice.wav"

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("fake audio")
            return destination

        validator = Mock()
        validator.validate.return_value = VoiceValidationResult(
            valid=True,
            quality=AudioQuality.EXCELLENT,
            duration=15.0,
            sample_rate=24000,
            channels=1,
            has_clipping=False,
            has_noise=False,
            has_silence=False,
            has_multiple_speakers=False,
            snr_db=25.0,
            error_message=None,
            suggestions=["音频质量优秀"],
        )
        asr = Mock()
        asr.transcribe.return_value = SimpleNamespace(
            text="收到好友从远方寄来的生日礼物",
            confidence=0.95,
        )
        storage = AsyncMock()
        storage.download_asset = fake_download
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={"voice_validator": validator, "asr": asr},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["tts"](
            ctx,
            {
                "operation": "voice_prepare",
                "owner_user_id": 5,
                "asset_id": 8,
                "voice_reference_text": "大家好，我是你们的老朋友。",
            },
        )

        assert result["valid"] is True
        assert result["voice_reference_text"] == "收到好友从远方寄来的生日礼物"
        assert result["validation_result"]["error_message"] is None
        assert not audio_path.exists()

    @pytest.mark.asyncio
    async def test_voice_prepare_validates_identifiers(self, tmp_path):
        """voice_prepare requires only owner_user_id and asset_id identifiers."""
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        with pytest.raises(ValueError, match="owner_user_id"):
            await HANDLERS["tts"](ctx, {"operation": "voice_prepare", "asset_id": 8})

        with pytest.raises(ValueError, match="asset_id"):
            await HANDLERS["tts"](ctx, {"operation": "voice_prepare", "owner_user_id": 5})

        for payload in (
            {
                "operation": "voice_prepare",
                "owner_user_id": True,
                "asset_id": 8,
            },
            {
                "operation": "voice_prepare",
                "owner_user_id": 5,
                "asset_id": True,
            },
        ):
            with pytest.raises(ValueError):
                await HANDLERS["tts"](ctx, payload)

    @pytest.mark.asyncio
    async def test_voice_prepare_returns_validation_result(self, tmp_path):
        """voice_prepare returns valid and validation_result."""
        from worker.capabilities.tts.schemas import VoiceValidationResult, AudioQuality

        audio_path = tmp_path / "input_voice.wav"
        audio_path.write_text("fake audio")

        fake_validation_result = VoiceValidationResult(
            valid=True,
            quality=AudioQuality.EXCELLENT,
            duration=15.0,
            sample_rate=16000,
            channels=1,
            has_clipping=False,
            has_noise=False,
            has_silence=False,
            has_multiple_speakers=False,
            snr_db=25.0,
            error_message=None,
            suggestions=["音频质量优秀"],
        )

        fake_validator = Mock()
        fake_validator.validate = Mock(return_value=fake_validation_result)

        fake_storage = AsyncMock()
        fake_storage.download_asset = AsyncMock(return_value=audio_path)
        fake_asr = Mock()
        fake_asr.transcribe.return_value = SimpleNamespace(
            text="朗读原文",
            confidence=0.95,
        )

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"voice_validator": fake_validator, "asr": fake_asr},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["tts"](ctx, {
            "operation": "voice_prepare",
            "owner_user_id": 5,
            "asset_id": 8,
        })

        assert result["valid"] is True
        assert result["validation_result"]["quality"] == "excellent"
        assert result["validation_result"]["duration"] == 15.0
        assert result["validation_result"]["sample_rate"] == 16000
        assert result["validation_result"]["snr_db"] == 25.0
        assert result["voice_reference_text"] == "朗读原文"

        fake_storage.download_asset.assert_awaited_once()
        fake_validator.validate.assert_called_once()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("transcription", [SimpleNamespace(text=""), ValueError("未检测到语音")])
    async def test_voice_prepare_rejects_audio_without_clear_transcription(
        self, tmp_path, transcription
    ):
        from worker.capabilities.tts.schemas import AudioQuality, VoiceValidationResult

        audio_path = tmp_path / "input_voice.wav"
        audio_path.write_text("fake audio")
        validator = Mock()
        validator.validate.return_value = VoiceValidationResult(
            valid=True,
            quality=AudioQuality.EXCELLENT,
            duration=15.0,
            sample_rate=16000,
            channels=1,
            has_clipping=False,
            has_noise=False,
            has_silence=False,
            has_multiple_speakers=False,
            snr_db=25.0,
            error_message=None,
            suggestions=[],
        )
        asr = Mock()
        if isinstance(transcription, Exception):
            asr.transcribe.side_effect = transcription
        else:
            asr.transcribe.return_value = transcription
        storage = AsyncMock()
        storage.download_asset = AsyncMock(return_value=audio_path)
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={"voice_validator": validator, "asr": asr},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        result = await HANDLERS["tts"](
            ctx,
            {"operation": "voice_prepare", "owner_user_id": 5, "asset_id": 8},
        )

        assert result["valid"] is False
        assert result["validation_result"]["error_message"] == "未检测到清晰人声，请重新录制"

    @pytest.mark.asyncio
    async def test_voice_prepare_checks_cancellation_before_download(self, tmp_path):
        """voice_prepare checks cancellation before download."""
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: True,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(LipsyncCancelled):
            await HANDLERS["tts"](ctx, {
                "operation": "voice_prepare",
                "owner_user_id": 5,
                "asset_id": 8,
                "voice_reference_text": "朗读原文",
            })

    @pytest.mark.asyncio
    async def test_voice_prepare_cancels_after_validation_and_cleans_up(self, tmp_path):
        from worker.capabilities.lipsync.pipeline import LipsyncCancelled
        from worker.capabilities.tts.schemas import AudioQuality, VoiceValidationResult

        audio_path = tmp_path / "task_42" / "input_voice.wav"

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("fake audio")
            return destination

        validator = Mock()
        validator.validate.return_value = VoiceValidationResult(
            valid=True,
            quality=AudioQuality.EXCELLENT,
            duration=15.0,
            sample_rate=16000,
            channels=1,
            has_clipping=False,
            has_noise=False,
            has_silence=False,
            has_multiple_speakers=False,
            snr_db=25.0,
            error_message=None,
            suggestions=["音频质量优秀"],
        )
        storage = AsyncMock()
        storage.download_asset = fake_download
        cancellation = iter((False, False, True))
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={"voice_validator": validator},
            cancel_check=lambda: next(cancellation),
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(LipsyncCancelled):
            await HANDLERS["tts"](
                ctx,
                {
                    "operation": "voice_prepare",
                    "owner_user_id": 5,
                    "asset_id": 8,
                    "voice_reference_text": "朗读原文",
                },
            )

        assert not audio_path.exists()

    @pytest.mark.asyncio
    async def test_voice_prepare_cleans_up_downloaded_audio(self, tmp_path):
        """voice_prepare removes downloaded audio after validation."""
        from worker.capabilities.tts.schemas import VoiceValidationResult, AudioQuality

        audio_path = tmp_path / "task_42" / "input_voice.wav"
        audio_path.parent.mkdir(parents=True, exist_ok=True)

        fake_validation_result = VoiceValidationResult(
            valid=True,
            quality=AudioQuality.EXCELLENT,
            duration=15.0,
            sample_rate=16000,
            channels=1,
            has_clipping=False,
            has_noise=False,
            has_silence=False,
            has_multiple_speakers=False,
            snr_db=25.0,
            error_message=None,
            suggestions=["音频质量优秀"],
        )

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.write_text("fake audio")
            return destination

        fake_validator = Mock()
        fake_validator.validate = Mock(return_value=fake_validation_result)

        fake_storage = AsyncMock()
        fake_storage.download_asset = fake_download
        fake_asr = Mock()
        fake_asr.transcribe.return_value = SimpleNamespace(
            text="朗读原文",
            confidence=0.95,
        )

        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=fake_storage,
            models={"voice_validator": fake_validator, "asr": fake_asr},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        await HANDLERS["tts"](ctx, {
            "operation": "voice_prepare",
            "owner_user_id": 5,
            "asset_id": 8,
            "voice_reference_text": "朗读原文",
        })

        # Verify cleanup: input_voice.wav should not exist
        assert not audio_path.exists(), "Downloaded audio should be cleaned up"

    @pytest.mark.asyncio
    async def test_voice_prepare_cleans_up_when_validation_raises(self, tmp_path):
        audio_path = tmp_path / "task_42" / "input_voice.wav"

        async def fake_download(asset_id, destination, *args, **kwargs):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text("fake audio")
            return destination

        validator = Mock()
        validator.validate.side_effect = RuntimeError("validation failed")
        storage = AsyncMock()
        storage.download_asset = fake_download
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=storage,
            models={"voice_validator": validator},
            cancel_check=lambda: False,
            backend_client=Mock(),
            worker_id="worker-001",
            lease_token="lease-001",
        )

        with pytest.raises(RuntimeError, match="validation failed"):
            await HANDLERS["tts"](
                ctx,
                {
                    "operation": "voice_prepare",
                    "owner_user_id": 5,
                    "asset_id": 8,
                    "voice_reference_text": "朗读原文",
                },
            )

        assert not audio_path.exists()


def test_voice_validator_logs_do_not_expose_local_path(tmp_path, monkeypatch, caplog):
    from worker.capabilities.tts.voice_validator import VoiceValidator

    secret_path = tmp_path / "private" / "voice.wav"
    validator = VoiceValidator()

    def fail_load(_path):
        raise RuntimeError(f"cannot read {secret_path}")

    monkeypatch.setattr(validator, "_load_audio", fail_load)

    with caplog.at_level("INFO"):
        validator.validate(secret_path)

    assert str(secret_path) not in caplog.text


def test_voice_validator_internal_errors_do_not_log_exception_text(caplog):
    from worker.capabilities.tts.voice_validator import VoiceValidator

    class InvalidAudio:
        def __len__(self):
            raise RuntimeError("RAW_EXCEPTION_SENTINEL")

    validator = VoiceValidator()

    with caplog.at_level("WARNING"):
        validator._detect_noise(InvalidAudio())
        validator._detect_multiple_speakers(InvalidAudio())

    assert "RAW_EXCEPTION_SENTINEL" not in caplog.text


class TestVideoGenerationHandler:
    """video_generation delegates to the complete orchestrator."""

    @pytest.mark.asyncio
    async def test_video_generation_delegates_to_orchestrator(self, tmp_path, monkeypatch):
        from worker import generation

        run_generation = AsyncMock(return_value={"final_video_url": "https://example.invalid/final.mp4"})
        monkeypatch.setattr(generation, "run_generation", run_generation)
        ctx = HandlerContext(
            task_id=42,
            workspace=tmp_path / "task_42",
            storage=Mock(),
            models={},
            cancel_check=lambda: False,
        )

        payload = {"project_id": 3}
        result = await HANDLERS["video_generation"](ctx, payload)

        assert result["final_video_url"].endswith("final.mp4")
        run_generation.assert_awaited_once_with(ctx, payload)
