from pathlib import Path
from dataclasses import replace
import json
import shutil
import subprocess

import pytest

from worker.media.storyboard import StoryboardAsset, build_storyboard


class Sentence:
    def __init__(self, sentence_id: str, duration_ms: int):
        self.sentence_id = sentence_id
        self.duration_ms = duration_ms


def test_builds_speech_insert_speech_timeline_with_audio_switching():
    intervals = build_storyboard(
        sentences=[Sentence("a", 2000), Sentence("b", 1500)],
        speech_segments=[
            {
                "id": "a",
                "overlay_asset_id": 11,
                "overlay_position": "top_left",
                "insert_asset_id": 12,
                "insert_duration_seconds": 3,
            },
            {"id": "b", "insert_asset_id": 13},
        ],
        assets={
            11: StoryboardAsset(Path("pip.mp4"), "video", 1000),
            12: StoryboardAsset(Path("photo.jpg"), "image", 0),
            13: StoryboardAsset(Path("insert.mp4"), "video", 2500),
        },
    )

    assert [(item.kind, item.start_ms, item.end_ms) for item in intervals] == [
        ("speech", 0, 2000),
        ("full_insert", 2000, 5000),
        ("speech", 5000, 6500),
        ("full_insert", 6500, 9000),
    ]
    assert [item.audio_source for item in intervals] == [
        "speech",
        "silence",
        "speech",
        "asset",
    ]
    assert [item.captions_enabled for item in intervals] == [True, False, True, False]
    assert intervals[0].overlay is not None
    assert intervals[0].overlay.position == "top_left"
    assert intervals[0].overlay.muted is True
    assert intervals[2].speech_source_start_ms == 2000


@pytest.mark.parametrize("duration", [0, 11])
def test_rejects_image_insert_duration_outside_one_to_ten_seconds(duration):
    with pytest.raises(ValueError, match="image insert duration"):
        build_storyboard(
            sentences=[Sentence("a", 1000)],
            speech_segments=[
                {
                    "id": "a",
                    "insert_asset_id": 12,
                    "insert_duration_seconds": duration,
                }
            ],
            assets={12: StoryboardAsset(Path("photo.jpg"), "image", 0)},
        )


def test_rejects_missing_referenced_asset():
    with pytest.raises(ValueError, match="storyboard asset 99 is unavailable"):
        build_storyboard(
            sentences=[Sentence("a", 1000)],
            speech_segments=[{"id": "a", "overlay_asset_id": 99}],
            assets={},
        )


def test_storyboard_contract_rejects_missing_insert_and_timeline_gap():
    from worker.media.storyboard import validate_storyboard_contract

    assets = {12: StoryboardAsset(Path("insert.mp4"), "video", 2000)}
    segments = [{"id": "a", "insert_asset_id": 12}, {"id": "b"}]
    intervals = build_storyboard(
        [Sentence("a", 1000), Sentence("b", 1000)],
        segments,
        assets,
    )

    with pytest.raises(ValueError, match="full_insert"):
        validate_storyboard_contract(
            segments,
            [
                intervals[0],
                replace(intervals[-1], start_ms=1000, end_ms=2000),
            ],
            assets,
        )

    with pytest.raises(ValueError, match="continuous"):
        validate_storyboard_contract(
            segments,
            [intervals[0], replace(intervals[1], start_ms=1100), intervals[2]],
            assets,
        )


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        ("top_left", (54, 96)),
        ("top_right", (702, 96)),
        ("bottom_left", (54, 1248)),
        ("bottom_right", (702, 1248)),
    ],
)
def test_overlay_uses_four_safe_corner_coordinates(position, expected):
    intervals = build_storyboard(
        sentences=[Sentence("a", 1000)],
        speech_segments=[
            {"id": "a", "overlay_asset_id": 11, "overlay_position": position}
        ],
        assets={11: StoryboardAsset(Path("pip.mp4"), "video", 500)},
    )

    assert intervals[0].overlay is not None
    assert intervals[0].overlay.pixel_coordinates(1080, 1920) == expected


def test_render_storyboard_builds_ordered_video_and_audio_concat(tmp_path, monkeypatch):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    photo = tmp_path / "photo.jpg"
    video = tmp_path / "insert.mp4"
    pip = tmp_path / "pip.mp4"
    output = tmp_path / "storyboard.mp4"
    for path in (avatar, speech, photo, video, pip):
        path.write_bytes(b"media")

    intervals = build_storyboard(
        sentences=[Sentence("a", 2000), Sentence("b", 1500)],
        speech_segments=[
            {
                "id": "a",
                "overlay_asset_id": 11,
                "overlay_position": "top_right",
                "insert_asset_id": 12,
                "insert_duration_seconds": 3,
            },
            {"id": "b", "insert_asset_id": 13},
        ],
        assets={
            11: StoryboardAsset(pip, "video", 1000),
            12: StoryboardAsset(photo, "image", 0),
            13: StoryboardAsset(video, "video", 2500),
        },
    )
    commands = []

    def run(command, **_kwargs):
        commands.append(command)
        output.write_bytes(b"result")

        class Result:
            returncode = 0
            stderr = ""

        return Result()

    monkeypatch.setattr("worker.media.scenes.run_interruptible", run)

    result = render_storyboard(
        StoryboardRenderRequest(
            avatar_video_path=avatar,
            speech_audio_path=speech,
            output_path=output,
            intervals=intervals,
        )
    )

    assert result.success is True
    command = commands[0]
    filter_graph = command[command.index("-filter_complex") + 1]
    input_paths = [command[index + 1] for index, value in enumerate(command) if value == "-i"]
    video_input_index = input_paths.index(str(video))
    assert "anullsrc=r=16000:cl=mono" in filter_graph
    assert f"[{video_input_index}:a]" in filter_graph
    assert "atrim=duration=2.5" in filter_graph
    assert "concat=n=4:v=1:a=1[storyboard_v][outa]" in filter_graph
    assert (
        "setsar=1,tpad=stop_mode=clone:stop_duration=2.0,"
        "trim=duration=2.0,setpts=PTS-STARTPTS[v0]"
    ) in filter_graph
    assert (
        "setsar=1,tpad=stop_mode=clone:stop_duration=1.5,"
        "trim=duration=1.5,setpts=PTS-STARTPTS[v2]"
    ) in filter_graph
    assert (
        "[storyboard_v]fps=25,tpad=stop_mode=clone:stop_duration=1,"
        "trim=end_frame=225,setpts=PTS-STARTPTS[outv]"
    ) in filter_graph
    assert filter_graph.count("tpad=stop_mode=clone") == 3
    assert command[command.index("-map") + 1] == "[outv]"
    assert command[command.index("-map", command.index("-map") + 1) + 1] == "[outa]"
    assert "-shortest" in command


def test_render_storyboard_uses_fixed_output_rate_bounded_interruptible_encoding(
    tmp_path, monkeypatch
):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "storyboard.mp4"
    avatar.write_bytes(b"media")
    speech.write_bytes(b"media")
    captured = {}
    cancel_check = lambda: False

    def run(command, **kwargs):
        captured["command"] = command
        captured.update(kwargs)

        class Result:
            returncode = 0
            stderr = ""

        return Result()

    monkeypatch.setattr("worker.media.scenes.run_interruptible", run, raising=False)

    result = render_storyboard(
        StoryboardRenderRequest(
            avatar_video_path=avatar,
            speech_audio_path=speech,
            output_path=output,
            intervals=build_storyboard(
                [Sentence("a", 73_000)], [{"id": "a"}], {}
            ),
            cancel_check=cancel_check,
            expected_duration_ms=73_000,
        )
    )

    assert result.success is True
    command = captured["command"]
    assert command[command.index("-c:v") + 1] == "libx264"
    assert command[command.index("-preset") + 1] == "veryfast"
    assert command[command.index("-r") + 1] == "25"
    assert command[command.index("-pix_fmt") + 1] == "yuv420p"
    assert command[command.index("-c:a") + 1] == "aac"
    assert "-shortest" in command
    assert "h264_nvenc" not in command
    assert "-tune" not in command
    assert "-rc" not in command
    assert "-cq" not in command
    assert "-b:v" not in command
    assert captured["timeout_seconds"] == 584
    assert captured["cancel_check"] is cancel_check
    assert captured["stage"] == "storyboard rendering"
    assert captured["expected_duration_ms"] == 73_000


@pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg/ffprobe not available",
)
def test_render_storyboard_pads_short_tail_to_audio_duration(tmp_path):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    insert = tmp_path / "insert.mp4"
    output = tmp_path / "storyboard.mp4"

    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=blue:s=270x480:r=25:d=2.84",
            "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(avatar),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=3",
            "-c:a", "pcm_s16le", str(speech),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "color=c=red:s=270x480:r=30:d=1",
            "-f", "lavfi", "-i", "sine=frequency=880:duration=1",
            "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", str(insert),
        ],
        check=True,
    )

    intervals = build_storyboard(
        [Sentence("a", 1500), Sentence("b", 1500)],
        [{"id": "a", "insert_asset_id": 1}, {"id": "b"}],
        {1: StoryboardAsset(insert, "video", 1000)},
    )
    result = render_storyboard(
        StoryboardRenderRequest(
            avatar_video_path=avatar,
            speech_audio_path=speech,
            output_path=output,
            intervals=intervals,
            expected_duration_ms=4000,
        )
    )
    assert result.success is True

    probe = json.loads(
        subprocess.run(
            [
                "ffprobe", "-v", "error", "-of", "json",
                "-show_entries", "stream=codec_type,duration,r_frame_rate",
                str(output),
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    streams = {stream["codec_type"]: stream for stream in probe["streams"]}
    video_duration = float(streams["video"]["duration"])
    audio_duration = float(streams["audio"]["duration"])
    assert streams["video"]["r_frame_rate"] == "25/1"
    assert abs(video_duration - 4.0) <= 0.04
    assert abs(audio_duration - 4.0) <= 0.04
    assert abs(video_duration - audio_duration) <= 0.12
    subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(output), "-f", "null", "-"],
        check=True,
    )


def test_render_storyboard_normalizes_speech_video_to_canvas_before_concat(
    tmp_path, monkeypatch
):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    output = tmp_path / "storyboard.mp4"
    avatar.write_bytes(b"media")
    speech.write_bytes(b"media")
    commands = []

    def run(command, **_kwargs):
        commands.append(command)

        class Result:
            returncode = 0
            stderr = ""

        return Result()

    monkeypatch.setattr("worker.media.scenes.run_interruptible", run)
    result = render_storyboard(
        StoryboardRenderRequest(
            avatar_video_path=avatar,
            speech_audio_path=speech,
            output_path=output,
            intervals=build_storyboard(
                [Sentence("a", 1000)], [{"id": "a"}], {}
            ),
        )
    )

    assert result.success is True
    filter_graph = commands[0][commands[0].index("-filter_complex") + 1]
    assert "scale=1080:1920:force_original_aspect_ratio=decrease" in filter_graph
    assert "pad=1080:1920:(ow-iw)/2:(oh-ih)/2" in filter_graph
    assert "setsar=1" in filter_graph


def test_render_storyboard_normalizes_fullscreen_asset_sar_before_concat(
    tmp_path, monkeypatch
):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    photo = tmp_path / "photo.jpg"
    output = tmp_path / "storyboard.mp4"
    for path in (avatar, speech, photo):
        path.write_bytes(b"media")
    commands = []

    def run(command, **_kwargs):
        commands.append(command)

        class Result:
            returncode = 0
            stderr = ""

        return Result()

    monkeypatch.setattr("worker.media.scenes.run_interruptible", run)
    intervals = build_storyboard(
        [Sentence("a", 1000)],
        [{"id": "a", "insert_asset_id": 12}],
        {12: StoryboardAsset(photo, "image", 0)},
    )

    assert render_storyboard(
        StoryboardRenderRequest(avatar, speech, output, intervals)
    ).success
    filter_graph = commands[0][commands[0].index("-filter_complex") + 1]
    assert (
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1,trim=duration=3.0"
        in filter_graph
    )


@pytest.mark.parametrize(("media_type", "suffix"), [("video", ".mp4"), ("image", ".jpg")])
def test_pip_media_is_looped_for_the_whole_speech_interval(
    tmp_path, monkeypatch, media_type, suffix
):
    from worker.media.scenes import StoryboardRenderRequest, render_storyboard

    avatar = tmp_path / "avatar.mp4"
    speech = tmp_path / "speech.wav"
    pip = tmp_path / f"pip{suffix}"
    output = tmp_path / "storyboard.mp4"
    for path in (avatar, speech, pip):
        path.write_bytes(b"media")
    intervals = build_storyboard(
        [Sentence("a", 3000)],
        [{"id": "a", "overlay_asset_id": 11}],
        {11: StoryboardAsset(pip, media_type, 1000 if media_type == "video" else 0)},
    )
    commands = []

    def run(command, **_kwargs):
        commands.append(command)

        class Result:
            returncode = 0
            stderr = ""

        return Result()

    monkeypatch.setattr("worker.media.scenes.run_interruptible", run)

    assert render_storyboard(
        StoryboardRenderRequest(avatar, speech, output, intervals)
    ).success
    command = commands[0]
    pip_input = command.index(str(pip))
    expected_loop = ["-stream_loop", "-1"] if media_type == "video" else ["-loop", "1"]
    assert command[pip_input - 3:pip_input - 1] == expected_loop
    assert "shortest=1" not in command[command.index("-filter_complex") + 1]


def test_offsets_caption_events_around_fullscreen_inserts():
    from worker.generation import _caption_events

    intervals = build_storyboard(
        sentences=[Sentence("0", 2000), Sentence("1", 1500)],
        speech_segments=[
            {"id": "0", "insert_asset_id": 12, "insert_duration_seconds": 3},
            {"id": "1"},
        ],
        assets={12: StoryboardAsset(Path("photo.jpg"), "image", 0)},
    )

    events = _caption_events(
        ["第一句话", "第二句话"],
        [2000, 1500],
        storyboard=intervals,
    )

    first_sentence = [event for event in events if event.end_ms <= 2000]
    second_sentence = [event for event in events if event.start_ms >= 5000]
    assert first_sentence
    assert second_sentence
    assert not [event for event in events if event.start_ms < 5000 and event.end_ms > 2000]


def test_final_render_uses_storyboard_embedded_audio(tmp_path, monkeypatch):
    import worker.media.final_render as final_render
    from worker.media.audio_concat import AudioInfo, ConcatenationResult
    from worker.media.captions import CaptionRenderResult
    from worker.media.final_render import RenderRequest, SentenceInput, render_video
    from worker.media.scenes import SceneRenderResult

    avatar = tmp_path / "avatar.mp4"
    audio = tmp_path / "speech.wav"
    insert = tmp_path / "insert.mp4"
    output = tmp_path / "final.mp4"
    avatar.write_bytes(b"avatar")
    audio.write_bytes(b"audio")
    insert.write_bytes(b"insert")
    intervals = build_storyboard(
        [Sentence("a", 1000)],
        [{"id": "a", "insert_asset_id": 12}],
        {12: StoryboardAsset(insert, "video", 2000)},
    )
    request = RenderRequest(
        sentences=[SentenceInput(sentence_id="a", audio_path=str(audio), duration_ms=1000)],
        avatar_video_path=str(avatar),
        output_path=str(output),
        storyboard=intervals,
    )
    mux_commands = []
    expected_durations = []

    monkeypatch.setattr(
        final_render,
        "get_audio_info",
        lambda _: AudioInfo(1000, 16000, 1, "pcm_s16le"),
    )
    monkeypatch.setattr(
        final_render,
        "concatenate_audio",
        lambda **kwargs: ConcatenationResult(True, kwargs["output_path"], 1000),
    )

    def storyboard_render(scene_request):
        expected_durations.append(scene_request.expected_duration_ms)
        scene_request.output_path.write_bytes(b"storyboard")
        return SceneRenderResult(True, scene_request.output_path)

    monkeypatch.setattr(final_render, "render_storyboard", storyboard_render)
    monkeypatch.setattr(
        final_render,
        "render_captions",
        lambda caption_request: CaptionRenderResult(True, caption_request.output_path),
    )

    def mux(command):
        mux_commands.append(command)
        Path(command[-1]).write_bytes(b"partial")

    monkeypatch.setattr(final_render, "run_checked", mux)

    def probe(command, **_kwargs):
        class Result:
            returncode = 0
            stderr = ""
            stdout = (
                '{"streams":[{"codec_type":"video","codec_name":"h264",'
                '"width":1080,"height":1920,"r_frame_rate":"25/1","nb_frames":"75","duration":"3.0"},'
                '{"codec_type":"audio","codec_name":"aac","duration":"3.0"}],'
                '"format":{"duration":"3.0"}}'
            )

        return Result()

    monkeypatch.setattr(final_render.subprocess, "run", probe)

    result = render_video(request)

    command = mux_commands[0]
    assert command.count("-i") == 1
    assert command[command.index("-map") + 1] == "0:v:0"
    assert command[command.index("-map", command.index("-map") + 1) + 1] == "0:a:0"
    assert result.total_duration_ms == 3000
    assert expected_durations == [3000]
