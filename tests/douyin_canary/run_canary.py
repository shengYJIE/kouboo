"""Run the fixed public Douyin import canary."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
import re
from pathlib import Path
import sys


EXPECTED_SAMPLE_COUNT = 50


def load_samples(path: Path) -> list[dict[str, str]]:
    samples = json.loads(path.read_text(encoding="utf-8"))
    ids = [sample.get("video_id", "") for sample in samples]
    valid = (
        len(samples) == EXPECTED_SAMPLE_COUNT
        and len(set(ids)) == EXPECTED_SAMPLE_COUNT
        and all(
            sample.get("eligibility") == "included"
            and re.fullmatch(r"\d+", video_id)
            and sample.get("url") == f"https://www.douyin.com/video/{video_id}"
            for sample, video_id in zip(samples, ids)
        )
    )
    if not valid:
        raise ValueError("canary sample set must contain exactly 50 unique included Douyin videos")
    return samples


def summarize_results(results: list[dict[str, object]]) -> dict[str, int | float]:
    denominator = len(results)
    successes = sum(result.get("status") == "success" for result in results)
    return {
        "denominator": denominator,
        "successes": successes,
        "failures": denominator - successes,
        "primary": sum(result.get("channel") == "primary" for result in results),
        "ytdlp": sum(result.get("channel") == "ytdlp" for result in results),
        "success_rate": round(successes * 100 / denominator, 2) if denominator else 0.0,
    }


async def run_canary(samples, import_url, concurrency: int, timeout: float):
    semaphore = asyncio.Semaphore(concurrency)

    async def run_one(sample):
        async with semaphore:
            try:
                result = await asyncio.wait_for(import_url(sample["url"]), timeout)
            except TimeoutError:
                return {
                    "video_id": sample["video_id"],
                    "status": "failure",
                    "error_code": "TIMEOUT",
                }
            except Exception as exc:
                return {
                    "video_id": sample["video_id"],
                    "status": "failure",
                    "error_code": getattr(exc, "code", type(exc).__name__),
                }
            return {
                "video_id": sample["video_id"],
                "status": "success",
                "channel": result.channel_used,
                "duration": result.duration,
            }

    return await asyncio.gather(*(run_one(sample) for sample in samples))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--samples",
        type=Path,
        default=Path(__file__).with_name("samples.json"),
    )
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--concurrency", type=int, default=5)
    parser.add_argument("--timeout", type=float, default=45)
    return parser.parse_args()


async def main() -> int:
    args = parse_args()
    repository_root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(repository_root / "backend"))
    from app.imports.douyin.service import DouyinImportService

    samples = load_samples(args.samples)
    service = DouyinImportService(timeout=int(args.timeout))
    results = await run_canary(
        samples,
        service.import_from_url,
        concurrency=args.concurrency,
        timeout=args.timeout,
    )
    summary = summarize_results(results)
    payload = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "threshold_percent": 98,
        "summary": summary,
        "results": results,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if summary["success_rate"] >= 98 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
