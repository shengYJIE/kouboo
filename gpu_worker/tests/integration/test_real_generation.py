"""Real ECS-to-RTX generation acceptance test."""
import hashlib
import json
import os
import secrets
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx
import pytest


def _required_real_e2e_environment() -> set[str]:
    return {
        "KOUBOO_REAL_E2E_BASE_URL",
        "KOUBOO_REAL_E2E_SOURCE_AUDIO",
        "KOUBOO_REAL_E2E_VOICE_AUDIO",
        "KOUBOO_REAL_E2E_VOICE_TEXT",
        "KOUBOO_REAL_E2E_AVATAR_VIDEO",
    }


def _require_acceptance_url(url: str) -> None:
    hostname = urlparse(url).hostname
    allowed = {"127.0.0.1", "localhost", "::1"}
    allowed.update(
        value.strip().lower()
        for value in os.getenv("KOUBOO_REAL_E2E_ALLOWED_HOSTS", "").split(",")
        if value.strip()
    )
    assert hostname is not None and hostname.lower() in allowed


def test_acceptance_url_rejects_public_host_by_default(monkeypatch):
    monkeypatch.delenv("KOUBOO_REAL_E2E_ALLOWED_HOSTS", raising=False)
    with pytest.raises(AssertionError):
        _require_acceptance_url("https://api.huameiwenhua.cn/health/ready")


def test_acceptance_url_allows_explicit_public_hosts(monkeypatch):
    monkeypatch.setenv(
        "KOUBOO_REAL_E2E_ALLOWED_HOSTS",
        "api.huameiwenhua.cn,kouboo.oss-cn-beijing.aliyuncs.com",
    )
    _require_acceptance_url("https://api.huameiwenhua.cn/health/ready")
    _require_acceptance_url(
        "https://kouboo.oss-cn-beijing.aliyuncs.com/outputs/task.mp4"
    )


def test_real_e2e_requires_matching_voice_transcript():
    assert "KOUBOO_REAL_E2E_VOICE_TEXT" in _required_real_e2e_environment()


def _expect(response: httpx.Response, status_code: int, operation: str) -> None:
    assert response.status_code == status_code, (
        f"{operation} returned HTTP {response.status_code}"
    )


def _upload_asset(
    client: httpx.Client,
    headers: dict[str, str],
    path: Path,
    asset_type: str,
    mime_type: str,
) -> int:
    response = client.post(
        "/assets",
        headers=headers,
        json={
            "filename": path.name,
            "asset_type": asset_type,
            "mime_type": mime_type,
            "size_bytes": path.stat().st_size,
        },
    )
    _expect(response, 201, f"create {asset_type} asset")
    payload = response.json()
    upload_url = payload["upload_url"]
    _require_acceptance_url(upload_url)
    with path.open("rb") as stream:
        upload = httpx.put(
            upload_url,
            content=stream,
            headers={"Content-Type": mime_type},
            timeout=120,
        )
    _expect(upload, 200, f"upload {asset_type} asset")
    return int(payload["asset_id"])


def _probe(path: Path) -> dict:
    result = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-of",
            "json",
            "-show_entries",
            "stream=codec_type,codec_name,duration,width,height,avg_frame_rate,nb_frames:format=duration",
            str(path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(result.stdout)


def _black_duration(path: Path) -> float:
    result = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-i",
            str(path),
            "-vf",
            "blackdetect=d=0.1:pix_th=0.10",
            "-an",
            "-f",
            "null",
            "-",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    durations = []
    for line in result.stderr.splitlines():
        if "black_duration:" in line:
            durations.append(float(line.split("black_duration:", 1)[1].split()[0]))
    return sum(durations)


@pytest.mark.real_model
def test_real_generation(tmp_path):
    if os.getenv("KOUBOO_REAL_E2E") != "1":
        pytest.skip("set KOUBOO_REAL_E2E=1 to run the deployed acceptance flow")

    required = _required_real_e2e_environment()
    missing = sorted(name for name in required if not os.getenv(name))
    if missing:
        pytest.skip(f"missing real E2E environment: {', '.join(missing)}")

    base_url = os.environ["KOUBOO_REAL_E2E_BASE_URL"].rstrip("/")
    _require_acceptance_url(base_url)
    source_audio = Path(os.environ["KOUBOO_REAL_E2E_SOURCE_AUDIO"])
    voice_audio = Path(os.environ["KOUBOO_REAL_E2E_VOICE_AUDIO"])
    avatar_video = Path(os.environ["KOUBOO_REAL_E2E_AVATAR_VIDEO"])
    for path in (source_audio, voice_audio, avatar_video):
        assert path.is_file(), f"acceptance media is missing: {path.name}"

    started = time.monotonic()
    with httpx.Client(base_url=base_url, timeout=30) as client:
        register = client.post(
            "/auth/register",
            json={
                "email": f"kouboo-e2e-{uuid.uuid4().hex}@example.com",
                "password": secrets.token_urlsafe(24),
            },
        )
        _expect(register, 201, "register acceptance user")
        headers = {"Authorization": f"Bearer {register.json()['access_token']}"}

        source_id = _upload_asset(
            client, headers, source_audio, "audio", "audio/mpeg"
        )
        voice_id = _upload_asset(
            client, headers, voice_audio, "audio", "audio/mpeg"
        )
        avatar_id = _upload_asset(
            client, headers, avatar_video, "video", "video/mp4"
        )

        project = client.post(
            "/projects",
            headers=headers,
            json={"title": "RTX 5090 real E2E acceptance", "config_json": "{}"},
        )
        _expect(project, 201, "create project")
        project_id = int(project.json()["id"])

        generation = client.post(
            f"/projects/{project_id}/generate",
            headers=headers,
            json={
                "source_audio_asset_id": source_id,
                "voice_asset_id": voice_id,
                "voice_reference_text": os.environ["KOUBOO_REAL_E2E_VOICE_TEXT"],
                "avatar_asset_id": avatar_id,
                "style_prompt": "自然、简洁的中文口语",
            },
        )
        _expect(generation, 202, "dispatch generation")
        task_id = int(generation.json()["task_id"])

        timeout_seconds = int(os.getenv("KOUBOO_REAL_E2E_TIMEOUT", "1800"))
        deadline = time.monotonic() + timeout_seconds
        task = None
        while time.monotonic() < deadline:
            response = client.get(f"/tasks/{task_id}", headers=headers)
            _expect(response, 200, "poll generation")
            task = response.json()
            if task["status"] in {"completed", "failed", "cancelled"}:
                break
            time.sleep(2)

        assert task is not None and task["status"] == "completed", (
            f"generation did not complete; final status={task and task['status']}"
        )
        output = json.loads(task["output_data"])
        final_url = output["final_video_url"]
        _require_acceptance_url(final_url)
        download = httpx.get(final_url, timeout=120)
        _expect(download, 200, "download final video")

    output_path = Path(
        os.getenv("KOUBOO_REAL_E2E_OUTPUT", str(tmp_path / "final_video.mp4"))
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(download.content)
    probe = _probe(output_path)
    streams = probe["streams"]
    stream_types = {stream["codec_type"] for stream in streams}
    assert stream_types == {"video", "audio"}
    video = next(stream for stream in streams if stream["codec_type"] == "video")
    audio = next(stream for stream in streams if stream["codec_type"] == "audio")
    video_duration = float(video.get("duration") or probe["format"]["duration"])
    audio_duration = float(audio.get("duration") or probe["format"]["duration"])
    assert abs(video_duration - audio_duration) <= 0.12
    black_duration = _black_duration(output_path)
    assert black_duration == 0

    evidence = {
        "task_id": task_id,
        "project_id": project_id,
        "asset_ids": [source_id, voice_id, avatar_id],
        "elapsed_seconds": round(time.monotonic() - started, 3),
        "output_size_bytes": output_path.stat().st_size,
        "output_sha256": hashlib.sha256(output_path.read_bytes()).hexdigest(),
        "stream_types": sorted(stream_types),
        "video_codec": video["codec_name"],
        "audio_codec": audio["codec_name"],
        "video_duration_seconds": video_duration,
        "audio_duration_seconds": audio_duration,
        "black_duration_seconds": black_duration,
        "sentence_count": len(output["sentences"]),
    }
    evidence_path = os.getenv("KOUBOO_REAL_E2E_EVIDENCE")
    if evidence_path:
        Path(evidence_path).write_text(
            json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
