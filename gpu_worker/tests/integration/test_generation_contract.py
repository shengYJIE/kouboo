from pathlib import Path
from types import SimpleNamespace

import pytest

from worker.task_handlers import HandlerContext


class PassThroughASR:
    def transcribe(self, *, initial_prompt=None, **kwargs):
        return SimpleNamespace(
            text=initial_prompt or "source transcript",
            language="zh",
            segments=[],
            confidence=0.9,
        )


@pytest.mark.asyncio
async def test_full_generation_runs_each_stage_once(tmp_path, monkeypatch, caplog):
    from worker import generation

    caplog.set_level("INFO")
    clock = iter(range(1000))
    monkeypatch.setattr(
        generation,
        "time",
        SimpleNamespace(monotonic=lambda: next(clock)),
        raising=False,
    )

    stages: list[str] = []
    progress: list[int] = []
    reported_stages: list[tuple[str, int]] = []
    uploads: list[tuple[str, str, str]] = []

    class Storage:
        async def download_asset(self, asset_id, destination, backend_client, **identity):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fixture")
            return destination

        async def upload_to_s3(self, local_path, key, content_type):
            uploads.append((Path(local_path).name, key, content_type))
            return f"https://example.invalid/{Path(local_path).name}"

    class ASR:
        def transcribe(self, *, initial_prompt=None, **kwargs):
            stages.append("tts_verify" if initial_prompt else "asr")
            return SimpleNamespace(
                text=initial_prompt or "原句。",
                language="zh",
                segments=[],
                confidence=0.9,
            )

    class Rewrite:
        def rewrite(self, request):
            stages.append("rewrite")
            return SimpleNamespace(
                rewritten_sentences=["改写句子"],
                emotions=[SimpleNamespace(value="neutral")],
            )

    class TTS:
        def synthesize(self, request):
            assert request.voice_profile.reference_audio.name == "voice_reference.wav"
            stages.append("tts")
            path = tmp_path / "sentence.wav"
            path.write_bytes(b"wav")
            return SimpleNamespace(audio_path=path, duration=1.0)

    def fake_concat(audio_files, output_path, **kwargs):
        output_path.write_bytes(b"wav")
        return SimpleNamespace(success=True, total_duration_ms=1000, error=None)

    def fake_run_checked(command, **kwargs):
        Path(command[-1]).write_bytes(b"mp4")

    def fake_lipsync(**kwargs):
        stages.append("lipsync")
        kwargs["progress_update"](1, 2)
        kwargs["progress_update"](2, 2)
        kwargs["output_path"].write_bytes(b"mp4")
        return {"segment_count": 1, "checks": []}

    def fake_render(request, cancel_check=None, progress_update=None):
        stages.append("render")
        if progress_update is not None:
            progress_update(85)
            progress_update(95)
        Path(request.output_path).write_bytes(b"mp4")
        return SimpleNamespace(
            video_path=request.output_path,
            cover_path=None,
            total_duration_ms=1000,
            timeline=[],
        )

    monkeypatch.setattr(generation, "concatenate_audio", fake_concat)
    monkeypatch.setattr(generation, "run_checked", fake_run_checked)
    monkeypatch.setattr(generation, "execute_segmented_lipsync", fake_lipsync)
    monkeypatch.setattr(generation, "render_video", fake_render)

    ctx = HandlerContext(
        task_id=42,
        workspace=tmp_path / "task-42",
        storage=Storage(),
        models={"asr": ASR(), "rewrite": Rewrite(), "tts": TTS(), "lstmsync_runner": object()},
        cancel_check=lambda: False,
        backend_client=object(),
        worker_id="worker-001",
        lease_token="lease-001",
        progress_update=progress.append,
        stage_update=lambda stage, value: reported_stages.append((stage, value)),
    )
    result = await generation.run_generation(
        ctx,
        {
            "project_id": 3,
            "source_audio_asset_id": 7,
            "voice_asset_id": 8,
            "voice_reference_text": "参考声音",
            "avatar_asset_id": 9,
            "style_prompt": "自然口语",
        },
    )

    assert stages == ["asr", "rewrite", "tts", "tts_verify", "lipsync", "render"]
    assert result["final_video_url"].startswith("https://example.invalid/")
    assert result["final_video_s3_key"] == "outputs/task_42/final_video.mp4"
    assert result["final_video_size_bytes"] == 3
    assert result["sentences"] == ["改写句子"]
    assert progress == []
    assert [stage for stage, _ in reported_stages] == [
        "resources",
        "resources",
        "speech",
        "lipsync",
        "lipsync",
        "lipsync",
        "render",
        "render",
        "render",
        "finalize",
        "finalize",
        "finalize",
    ]
    assert all(0 <= value <= 100 for _, value in reported_stages)
    assert reported_stages[-1] == ("finalize", 100)
    assert ("preview.jpg", "outputs/task_42/preview.jpg", "image/jpeg") in uploads
    assert result["preview_object_key"] == "outputs/task_42/preview.jpg"
    timing_messages = [
        record.getMessage()
        for record in caplog.records
        if record.getMessage().startswith("generation_timing ")
    ]
    assert {
        message.split(" stage=", 1)[1].split(" ", 1)[0]
        for message in timing_messages
    } == {
        "asset_download",
        "tts",
        "whisper_validation",
        "lstmsync",
        "storyboard",
        "oss_upload",
    }
    assert all("task_id=42" in message and "duration_ms=" in message for message in timing_messages)
    assert all("lease-001" not in message for message in timing_messages)
    assert all("参考声音" not in message and "改写句子" not in message for message in timing_messages)


@pytest.mark.asyncio
async def test_generation_uses_confirmed_script_and_render_config(tmp_path, monkeypatch):
    from worker import generation

    synthesized: list[str] = []
    captured = {}
    uploads: list[tuple[str, str, str]] = []
    commands: list[list[str]] = []

    class Storage:
        async def download_asset(self, asset_id, destination, backend_client, **identity):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fixture")
            return destination

        async def upload_to_s3(self, local_path, key, content_type):
            uploads.append((Path(local_path).name, key, content_type))
            return f"https://example.invalid/{Path(local_path).name}"

    class ForbiddenModel:
        def __getattr__(self, name):
            raise AssertionError("ASR and rewrite must not run for a confirmed script")

    class TTS:
        def synthesize(self, request):
            synthesized.append(request.text)
            path = tmp_path / f"sentence-{len(synthesized)}.wav"
            path.write_bytes(b"wav")
            return SimpleNamespace(audio_path=path, duration=1.0)

    def fake_concat(audio_files, output_path, **kwargs):
        output_path.write_bytes(b"wav")
        return SimpleNamespace(success=True, total_duration_ms=2000, error=None)

    def fake_run_checked(command, **kwargs):
        commands.append(command)
        Path(command[-1]).write_bytes(b"mp4")

    def fake_lipsync(**kwargs):
        kwargs["output_path"].write_bytes(b"mp4")
        return {"segment_count": 1, "checks": []}

    def fake_render(request, cancel_check=None, progress_update=None):
        captured["request"] = request
        Path(request.output_path).write_bytes(b"mp4")
        cover_path = tmp_path / "styled-cover.jpg"
        cover_path.write_bytes(b"jpeg")
        return SimpleNamespace(
            video_path=request.output_path,
            cover_path=str(cover_path),
            total_duration_ms=2000,
            timeline=[],
        )

    monkeypatch.setattr(generation, "concatenate_audio", fake_concat)
    monkeypatch.setattr(generation, "run_checked", fake_run_checked)
    monkeypatch.setattr(generation, "execute_segmented_lipsync", fake_lipsync)
    monkeypatch.setattr(generation, "render_video", fake_render)

    ctx = HandlerContext(
        task_id=43,
        workspace=tmp_path / "task-43",
        storage=Storage(),
        models={
            "asr": PassThroughASR(),
            "rewrite": ForbiddenModel(),
            "tts": TTS(),
            "lstmsync_runner": object(),
        },
        cancel_check=lambda: False,
        backend_client=object(),
        worker_id="worker-001",
        lease_token="lease-001",
    )
    result = await generation.run_generation(
        ctx,
        {
            "project_id": 3,
            "source_audio_asset_id": 7,
            "voice_asset_id": 8,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": 9,
            "script": "First sentence。Second sentence。",
            "subtitle": {"enabled": True, "font_size": 42, "position": "top"},
            "cover": {
                "title": "Styled project",
                "title_font_family": "Noto Serif SC",
                "title_font_size": 78,
                "title_color": {"r": 255, "g": 224, "b": 68, "a": 1.0},
                "title_x": 0.42,
                "title_y": 0.18,
            },
            "scenes": [
                {
                    "asset_id": 10,
                    "mode": "pip",
                    "start_seconds": 0,
                    "end_seconds": 2,
                    "pip_position": "top_left",
                }
            ],
        },
    )

    assert synthesized == ["First sentence。", "Second sentence。"]
    assert result["sentences"] == synthesized
    request = captured["request"]
    assert [event.text for event in request.caption_events] == [
        "First sentence",
        "Second sentence",
    ]
    assert all(event.font_size == 72 for event in request.caption_events)
    assert all(event.y_normalized == 0.15 for event in request.caption_events)
    assert request.cover_config.title == "Styled project"
    assert request.cover_config.title_font_family == "Noto Serif SC"
    assert [scene.sentence_id for scene in request.scenes] == ["0", "1"]
    assert all(scene.mode == "pip" for scene in request.scenes)
    assert (
        "styled-cover.jpg",
        "outputs/task_43/preview.jpg",
        "image/jpeg",
    ) in uploads
    assert not any(Path(command[-1]).name == "preview.jpg" for command in commands)


@pytest.mark.asyncio
async def test_confirmed_script_does_not_download_source_audio(tmp_path, monkeypatch):
    from worker import generation

    downloads: list[int] = []

    class Storage:
        async def download_asset(self, asset_id, destination, backend_client, **identity):
            downloads.append(asset_id)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fixture")
            return destination

        async def upload_to_s3(self, local_path, key, content_type):
            return f"https://example.invalid/{Path(local_path).name}"

    class TTS:
        def synthesize(self, request):
            path = tmp_path / "sentence.wav"
            path.write_bytes(b"wav")
            return SimpleNamespace(audio_path=path, duration=1.0)

    def fake_concat(audio_files, output_path, **kwargs):
        output_path.write_bytes(b"wav")
        return SimpleNamespace(success=True, total_duration_ms=1000, error=None)

    def fake_run_checked(command, **kwargs):
        Path(command[-1]).write_bytes(b"mp4")

    monkeypatch.setattr(generation, "concatenate_audio", fake_concat)
    monkeypatch.setattr(generation, "run_checked", fake_run_checked)
    monkeypatch.setattr(
        generation,
        "execute_segmented_lipsync",
        lambda **kwargs: kwargs["output_path"].write_bytes(b"mp4"),
    )

    def fake_render(request, cancel_check=None, progress_update=None):
        Path(request.output_path).write_bytes(b"mp4")
        return SimpleNamespace(
            video_path=request.output_path,
            cover_path=None,
            total_duration_ms=1000,
            timeline=[],
        )

    monkeypatch.setattr(generation, "render_video", fake_render)
    ctx = HandlerContext(
        task_id=44,
        workspace=tmp_path / "task-44",
        storage=Storage(),
        models={"asr": PassThroughASR(), "tts": TTS(), "lstmsync_runner": object()},
        cancel_check=lambda: False,
        backend_client=object(),
        worker_id="worker-001",
        lease_token="lease-001",
    )

    await generation.run_generation(
        ctx,
        {
            "voice_asset_id": 8,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": 9,
            "script": "Confirmed script.",
        },
    )

    assert downloads == [8, 9]


@pytest.mark.asyncio
async def test_generation_builds_storyboard_and_downloads_each_asset_once(tmp_path, monkeypatch):
    from worker import generation

    downloads: list[int] = []
    probed_assets: list[str] = []
    captured = {}

    class Storage:
        async def download_asset(self, asset_id, destination, backend_client, **identity):
            downloads.append(asset_id)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fixture")
            return destination

        async def upload_to_s3(self, local_path, key, content_type):
            return "https://example.invalid/final.mp4"

    class TTS:
        def synthesize(self, request):
            path = tmp_path / f"{request.sentence_id}.wav"
            path.write_bytes(b"wav")
            return SimpleNamespace(audio_path=path, duration=1.0)

    def concatenate(audio_files, output_path, **kwargs):
        output_path.write_bytes(b"wav")
        return SimpleNamespace(success=True, total_duration_ms=2000, error=None)

    monkeypatch.setattr(generation, "concatenate_audio", concatenate)
    def get_asset_info(path):
        probed_assets.append(path.name)
        return SimpleNamespace(
            is_video=True,
            duration_ms=1000,
            has_video=True,
            has_audio=True,
        )

    monkeypatch.setattr(generation, "get_asset_info", get_asset_info)
    monkeypatch.setattr(generation, "run_checked", lambda command, **kwargs: Path(command[-1]).write_bytes(b"mp4"))
    monkeypatch.setattr(
        generation,
        "execute_segmented_lipsync",
        lambda **kwargs: kwargs["output_path"].write_bytes(b"mp4"),
    )

    def render(request, cancel_check=None, progress_update=None):
        captured["request"] = request
        Path(request.output_path).write_bytes(b"mp4")
        return SimpleNamespace(video_path=request.output_path, cover_path=None, total_duration_ms=5000, timeline=[])

    monkeypatch.setattr(generation, "render_video", render)
    ctx = HandlerContext(
        task_id=45,
        workspace=tmp_path / "task-45",
        storage=Storage(),
        models={"asr": PassThroughASR(), "tts": TTS(), "lstmsync_runner": object()},
        cancel_check=lambda: False,
        backend_client=object(),
        worker_id="worker-001",
        lease_token="lease-001",
    )

    result = await generation.run_generation(
        ctx,
        {
            "voice_asset_id": 8,
            "voice_reference_text": "Reference voice text.",
            "avatar_asset_id": 9,
            "script": "甲" * 60 + "。第二句话。",
            "speech_segments": [
                {
                    "id": "0",
                    "text": "甲" * 60 + "。",
                    "overlay_asset_id": 10,
                    "overlay_media_type": "image",
                    "insert_asset_id": 11,
                    "insert_media_type": "video",
                },
                {"id": "1", "text": "第二句话。"},
            ],
        },
    )

    assert downloads[:2] == [8, 9]
    assert sorted(downloads) == [8, 9, 10, 11]
    assert probed_assets == ["scene_asset_11"]
    assert result["sentences"] == [
        "甲" * 25,
        "甲" * 25,
        "甲" * 10 + "。",
        "第二句话。",
    ]
    storyboard = captured["request"].storyboard
    assert [item.kind for item in storyboard] == [
        "speech",
        "speech",
        "speech",
        "full_insert",
        "speech",
    ]
    assert [item.speech_id for item in storyboard if item.kind == "speech"] == [
        "0",
        "1",
        "2",
        "3",
    ]
    assert {
        item.overlay.asset.media_type
        for item in storyboard
        if item.overlay is not None
    } == {"image"}
    assert [
        item.asset.media_type
        for item in storyboard
        if item.kind == "full_insert"
    ] == ["video"]
    assert captured["request"].scenes is None
    assert (
        min(
            event.start_ms
            for event in captured["request"].caption_events
                if event.text == "第二句话"
        )
        == 4000
    )


def _long_tts_context(
    tmp_path, monkeypatch, *, fail_twice: bool, no_speech: bool = False
):
    from worker import generation

    expected = [
        "甲" * 25,
        "甲" * 25,
        "甲" * 10 + "乙" * 15,
        "乙" * 25,
        "乙" * 20 + "。",
    ]
    synthesized_indexes: list[int] = []
    asr_prompts: list[str] = []
    failed_paths: list[Path] = []
    lipsync_calls: list[bool] = []
    attempts: dict[int, int] = {}

    class Storage:
        async def download_asset(self, asset_id, destination, backend_client, **identity):
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(b"fixture")
            return destination

        async def upload_to_s3(self, local_path, key, content_type):
            return "https://example.invalid/final.mp4"

    class TTS:
        def synthesize(self, request):
            index = int(request.sentence_id)
            attempts[index] = attempts.get(index, 0) + 1
            synthesized_indexes.append(index)
            path = tmp_path / f"sentence-{index}-attempt-{attempts[index]}.wav"
            path.write_bytes(b"wav")
            if index == 2 and attempts[index] == 1:
                failed_paths.append(path)
            return SimpleNamespace(audio_path=path, duration=1.0)

    class ASR:
        def transcribe(self, *, initial_prompt=None, **kwargs):
            asr_prompts.append(initial_prompt)
            failures = asr_prompts.count(expected[2])
            if (
                no_speech
                and initial_prompt == expected[2]
                and (fail_twice or failures == 1)
            ):
                raise ValueError("未检测到语音")
            text = (
                "漏读"
                if initial_prompt == expected[2] and (fail_twice or failures == 1)
                else initial_prompt
            )
            return SimpleNamespace(
                text=text,
                language="zh",
                segments=[],
                confidence=0.9,
            )

    def fake_concat(audio_files, output_path, **kwargs):
        output_path.write_bytes(b"wav")
        return SimpleNamespace(success=True, total_duration_ms=3000, error=None)

    def fake_run_checked(command, **kwargs):
        Path(command[-1]).write_bytes(b"mp4")

    def fake_lipsync(**kwargs):
        lipsync_calls.append(True)
        kwargs["output_path"].write_bytes(b"mp4")
        return {"segment_count": 1, "checks": []}

    def fake_render(request, cancel_check=None, progress_update=None):
        Path(request.output_path).write_bytes(b"mp4")
        return SimpleNamespace(
            video_path=request.output_path,
            cover_path=None,
            total_duration_ms=3000,
            timeline=[],
        )

    monkeypatch.setattr(generation, "concatenate_audio", fake_concat)
    monkeypatch.setattr(generation, "run_checked", fake_run_checked)
    monkeypatch.setattr(generation, "execute_segmented_lipsync", fake_lipsync)
    monkeypatch.setattr(generation, "render_video", fake_render)
    ctx = HandlerContext(
        task_id=46,
        workspace=tmp_path / "task-46",
        storage=Storage(),
        models={"asr": ASR(), "tts": TTS(), "lstmsync_runner": object()},
        cancel_check=lambda: False,
        backend_client=object(),
        worker_id="worker-001",
        lease_token="lease-001",
    )
    payload = {
        "voice_asset_id": 8,
        "voice_reference_text": "Reference voice text.",
        "avatar_asset_id": 9,
        "script": "甲" * 60 + "乙" * 60 + "。",
        "subtitle": {"enabled": False},
    }
    return (
        generation,
        ctx,
        payload,
        expected,
        synthesized_indexes,
        asr_prompts,
        failed_paths,
        lipsync_calls,
    )


@pytest.mark.asyncio
async def test_generation_retries_only_failed_tts_segment_once(tmp_path, monkeypatch):
    (
        generation,
        ctx,
        payload,
        expected,
        synthesized_indexes,
        asr_prompts,
        failed_paths,
        _,
    ) = _long_tts_context(tmp_path, monkeypatch, fail_twice=False)
    content_checks = 0
    original_check = generation.assert_tts_content_matches

    def count_content_check(*args, **kwargs):
        nonlocal content_checks
        content_checks += 1
        return original_check(*args, **kwargs)

    monkeypatch.setattr(generation, "assert_tts_content_matches", count_content_check)

    result = await generation.run_generation(ctx, payload)

    assert result["sentences"] == expected
    assert synthesized_indexes == [0, 1, 2, 2, 3, 4]
    assert asr_prompts == [
        expected[0],
        expected[1],
        expected[2],
        expected[2],
        expected[3],
        expected[4],
    ]
    assert failed_paths and not failed_paths[0].exists()
    assert content_checks == len(asr_prompts)


@pytest.mark.asyncio
async def test_generation_retries_tts_segment_after_no_speech(tmp_path, monkeypatch):
    (
        generation,
        ctx,
        payload,
        expected,
        synthesized_indexes,
        _,
        failed_paths,
        _,
    ) = _long_tts_context(
        tmp_path,
        monkeypatch,
        fail_twice=False,
        no_speech=True,
    )

    result = await generation.run_generation(ctx, payload)

    assert result["sentences"] == expected
    assert synthesized_indexes == [0, 1, 2, 2, 3, 4]
    assert failed_paths and not failed_paths[0].exists()


@pytest.mark.asyncio
async def test_generation_reports_no_speech_after_second_attempt(tmp_path, monkeypatch):
    generation, ctx, payload, *_ = _long_tts_context(
        tmp_path,
        monkeypatch,
        fail_twice=True,
        no_speech=True,
    )

    with pytest.raises(
        RuntimeError,
        match=(
            r"TTS segment 2 content mismatch: "
            r"coverage=0\.000, confidence=0\.000"
        ),
    ):
        await generation.run_generation(ctx, payload)


@pytest.mark.asyncio
async def test_generation_rejects_segment_after_second_content_mismatch(tmp_path, monkeypatch):
    (
        generation,
        ctx,
        payload,
        _,
        _,
        _,
        _,
        lipsync_calls,
    ) = _long_tts_context(tmp_path, monkeypatch, fail_twice=True)

    with pytest.raises(
        RuntimeError,
        match=r"TTS segment 2 content mismatch: coverage=.*confidence=.*",
    ):
        await generation.run_generation(ctx, payload)

    assert lipsync_calls == []


@pytest.mark.asyncio
async def test_generation_rechecks_latin_dominant_segment_with_auto_language(
    tmp_path, monkeypatch
):
    generation, ctx, payload, _, synthesized_indexes, *_ = _long_tts_context(
        tmp_path, monkeypatch, fail_twice=False
    )
    payload["script"] = "Rei viene trends了。"
    languages = []

    class ASR:
        def transcribe(self, *, language=None, initial_prompt=None, **kwargs):
            languages.append(language)
            return SimpleNamespace(
                text=initial_prompt if language is None else "瑞维尼趋势了",
                language=language or "it",
                segments=[],
                confidence=0.9,
            )

    ctx.models["asr"] = ASR()

    result = await generation.run_generation(ctx, payload)

    assert result["sentences"] == ["Rei viene trends了。"]
    assert languages == ["zh", None]
    assert synthesized_indexes == [0]
