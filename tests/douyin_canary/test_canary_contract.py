import importlib.util
import asyncio
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


CANARY_DIR = Path(__file__).parent
SPEC = importlib.util.spec_from_file_location("douyin_canary_runner", CANARY_DIR / "run_canary.py")
assert SPEC and SPEC.loader
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


def test_canary_artifacts_exist():
    assert (CANARY_DIR / "samples.json").is_file()
    assert (CANARY_DIR / "run_canary.py").is_file()


def test_locked_sample_set_is_fixed_and_input_compliant():
    load_samples = getattr(RUNNER, "load_samples", None)
    assert callable(load_samples)

    samples = load_samples(CANARY_DIR / "samples.json")

    assert len(samples) == 50
    assert len({sample["video_id"] for sample in samples}) == 50
    assert all(sample["eligibility"] == "included" for sample in samples)
    assert all(sample["url"].endswith(f'/video/{sample["video_id"]}') for sample in samples)


def test_summary_keeps_runtime_failures_in_the_fixed_denominator():
    summarize_results = getattr(RUNNER, "summarize_results", None)
    assert callable(summarize_results)

    summary = summarize_results([
        {"status": "success", "channel": "primary"},
        {"status": "success", "channel": "ytdlp"},
        {"status": "failure", "error_code": "VIDEO_PRIVATE"},
    ])

    assert summary == {
        "denominator": 3,
        "successes": 2,
        "failures": 1,
        "primary": 1,
        "ytdlp": 1,
        "success_rate": 66.67,
    }


@pytest.mark.asyncio
async def test_runner_bounds_concurrency():
    run_canary = getattr(RUNNER, "run_canary", None)
    assert callable(run_canary)
    active = 0
    max_active = 0

    async def import_url(_url):
        nonlocal active, max_active
        active += 1
        max_active = max(max_active, active)
        await asyncio.sleep(0.01)
        active -= 1
        return SimpleNamespace(channel_used="primary", duration=1.0)

    samples = [
        {"video_id": str(index), "url": f"https://www.douyin.com/video/{index}"}
        for index in range(4)
    ]
    results = await run_canary(samples, import_url, concurrency=2, timeout=1)

    assert max_active == 2
    assert all(result["status"] == "success" for result in results)


@pytest.mark.asyncio
async def test_runner_records_timeout_as_failure():
    async def import_url(_url):
        await asyncio.sleep(0.05)

    results = await RUNNER.run_canary(
        [{"video_id": "1", "url": "https://www.douyin.com/video/1"}],
        import_url,
        concurrency=1,
        timeout=0.001,
    )

    assert results == [{
        "video_id": "1",
        "status": "failure",
        "error_code": "TIMEOUT",
    }]


@pytest.mark.asyncio
async def test_runner_records_parser_error_without_reclassifying_it():
    class ParserError(Exception):
        code = "VIDEO_PRIVATE"

    async def import_url(_url):
        raise ParserError("must not leak into output")

    results = await RUNNER.run_canary(
        [{"video_id": "1", "url": "https://www.douyin.com/video/1"}],
        import_url,
        concurrency=1,
        timeout=1,
    )

    assert results == [{
        "video_id": "1",
        "status": "failure",
        "error_code": "VIDEO_PRIVATE",
    }]


def test_runner_exposes_a_cli():
    completed = subprocess.run(
        [sys.executable, str(CANARY_DIR / "run_canary.py"), "--help"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "--output" in completed.stdout
    assert "--concurrency" in completed.stdout
    assert "--timeout" in completed.stdout
