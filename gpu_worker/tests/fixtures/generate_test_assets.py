#!/usr/bin/env python3
"""生成最小的测试资产文件用于集成测试。

使用 FFmpeg 创建：
- 测试音频文件（短音频）
- 测试视频文件（数字人视频）
- 测试图片文件（资产）
"""
import subprocess
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent


def generate_test_audio():
    """生成测试音频：1秒 16kHz mono 正弦波。"""
    output = FIXTURES_DIR / "test_audio_1s.wav"
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "sine=frequency=440:duration=1",
        "-ar", "16000",
        "-ac", "1",
        str(output)
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"✓ 生成测试音频: {output.name} ({output.stat().st_size} bytes)")


def generate_test_video():
    """生成测试视频：3秒 1080x1920 纯色视频 + 静音音轨。"""
    output = FIXTURES_DIR / "test_avatar_3s.mp4"
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "color=c=blue:s=1080x1920:d=3",
        "-f", "lavfi",
        "-i", "anullsrc=r=16000:cl=mono",
        "-t", "3",
        "-pix_fmt", "yuv420p",
        str(output)
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"✓ 生成测试视频: {output.name} ({output.stat().st_size} bytes)")


def generate_test_image():
    """生成测试图片：640x480 纯色 PNG。"""
    output = FIXTURES_DIR / "test_asset.png"
    cmd = [
        "ffmpeg", "-y",
        "-f", "lavfi",
        "-i", "color=c=red:s=640x480:d=0.1",
        "-frames:v", "1",
        str(output)
    ]
    subprocess.run(cmd, check=True, capture_output=True)
    print(f"✓ 生成测试图片: {output.name} ({output.stat().st_size} bytes)")


def generate_short_videos():
    """生成两个短视频用于场景测试：1秒和2秒。"""
    for duration in [1, 2]:
        output = FIXTURES_DIR / f"test_video_{duration}s.mp4"
        cmd = [
            "ffmpeg", "-y",
            "-f", "lavfi",
            "-i", f"color=c=green:s=640x480:d={duration}",
            "-f", "lavfi",
            "-i", "anullsrc=r=16000:cl=mono",
            "-t", str(duration),
            "-pix_fmt", "yuv420p",
            str(output)
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        print(f"✓ 生成测试视频: {output.name} ({output.stat().st_size} bytes)")


if __name__ == "__main__":
    print("开始生成测试资产文件...")
    print()

    try:
        generate_test_audio()
        generate_test_video()
        generate_test_image()
        generate_short_videos()
        print()
        print("✅ 所有测试资产生成完成")
    except subprocess.CalledProcessError as e:
        print(f"❌ FFmpeg 错误: {e}")
        print(f"输出: {e.stderr.decode() if e.stderr else 'N/A'}")
        raise
    except Exception as e:
        print(f"❌ 生成失败: {e}")
        raise
