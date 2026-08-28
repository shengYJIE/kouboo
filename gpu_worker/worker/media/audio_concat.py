"""
Audio concatenation for sentence-based video rendering.

This module handles:
- Sample rate unification across different audio files
- Crossfade at sentence boundaries to avoid clicks
- Duration tracking to match timeline calculations
"""

import logging
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)


@dataclass
class AudioInfo:
    """Audio file metadata."""
    duration_ms: int
    sample_rate: int
    channels: int
    codec: str


@dataclass
class ConcatenationResult:
    """Result of audio concatenation."""
    success: bool
    output_path: Optional[Path] = None
    total_duration_ms: int = 0
    error: Optional[str] = None


def get_audio_info(audio_path: Path) -> AudioInfo:
    """Extract audio metadata using ffprobe.

    Args:
        audio_path: Path to audio file

    Returns:
        AudioInfo with duration, sample rate, channels, codec

    Raises:
        FileNotFoundError: If audio file doesn't exist
        RuntimeError: If ffprobe fails
    """
    if not audio_path.exists():
        raise FileNotFoundError(f"Audio file not found: {audio_path}")

    try:
        # Use ffprobe to get audio info
        # Container duration remains available when short WAV stream duration is N/A.
        cmd = [
            'ffprobe',
            '-v', 'error',
            '-select_streams', 'a:0',
            '-show_entries', 'stream=sample_rate,channels,codec_name:format=duration',
            '-of', 'default=noprint_wrappers=1',
            str(audio_path)
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=True
        )

        # Parse output
        info_dict = {}
        for line in result.stdout.strip().split('\n'):
            if '=' in line:
                key, value = line.split('=', 1)
                info_dict[key] = value

        duration_str = info_dict.get('duration')
        if not duration_str or duration_str == 'N/A':
            raise ValueError("missing format duration")
        duration_s = float(duration_str)

        sample_rate = int(info_dict.get('sample_rate', 0))
        channels = int(info_dict.get('channels', 0))
        codec = info_dict.get('codec_name', 'unknown')

        return AudioInfo(
            duration_ms=int(duration_s * 1000),
            sample_rate=sample_rate,
            channels=channels,
            codec=codec
        )

    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"ffprobe failed: {e.stderr}") from e
    except (KeyError, ValueError) as e:
        raise RuntimeError(f"Failed to parse ffprobe output: {e}") from e


def concatenate_audio(
    audio_files: List[Path],
    output_path: Path,
    target_sample_rate: int = 16000,
    target_channels: int = 1,
    crossfade_ms: int = 50
) -> ConcatenationResult:
    """Concatenate multiple audio files into a single track.

    Args:
        audio_files: List of audio file paths in order
        output_path: Output file path
        target_sample_rate: Target sample rate (default: 16000 Hz for LstmSync)
        target_channels: Target channels (default: 1 for mono)
        crossfade_ms: Crossfade duration in milliseconds (default: 50ms)

    Returns:
        ConcatenationResult with success status and output info

    Process:
        1. Validate inputs
        2. Convert all files to target sample rate and channels
        3. Apply crossfade at boundaries
        4. Concatenate into output file
    """
    # Validate inputs
    if not audio_files:
        return ConcatenationResult(
            success=False,
            error="No audio files provided"
        )

    # Check all files exist
    for audio_file in audio_files:
        if not audio_file.exists():
            return ConcatenationResult(
                success=False,
                error=f"Audio file not found: {audio_file}"
            )

    try:
        # Single file: just convert
        if len(audio_files) == 1:
            return _convert_single_file(
                audio_files[0],
                output_path,
                target_sample_rate,
                target_channels
            )

        # Multiple files: convert and concatenate
        return _concatenate_multiple_files(
            audio_files,
            output_path,
            target_sample_rate,
            target_channels,
            crossfade_ms
        )

    except Exception as e:
        logger.error(f"Audio concatenation failed: {e}", exc_info=True)
        return ConcatenationResult(
            success=False,
            error=str(e)
        )


def _convert_single_file(
    input_path: Path,
    output_path: Path,
    target_sample_rate: int,
    target_channels: int
) -> ConcatenationResult:
    """Convert single audio file to target format.

    Args:
        input_path: Input audio file
        output_path: Output audio file
        target_sample_rate: Target sample rate
        target_channels: Target channels

    Returns:
        ConcatenationResult
    """
    cmd = [
        'ffmpeg',
        '-i', str(input_path),
        '-ar', str(target_sample_rate),
        '-ac', str(target_channels),
        '-y',  # Overwrite output
        str(output_path)
    ]

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True
    )

    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg conversion failed: {result.stderr}")

    # Get output duration
    info = get_audio_info(output_path)

    return ConcatenationResult(
        success=True,
        output_path=output_path,
        total_duration_ms=info.duration_ms
    )


def _concatenate_multiple_files(
    audio_files: List[Path],
    output_path: Path,
    target_sample_rate: int,
    target_channels: int,
    crossfade_ms: int
) -> ConcatenationResult:
    """Concatenate multiple audio files with crossfade.

    Args:
        audio_files: List of input audio files
        output_path: Output audio file
        target_sample_rate: Target sample rate
        target_channels: Target channels
        crossfade_ms: Crossfade duration

    Returns:
        ConcatenationResult

    Implementation:
        Uses ffmpeg's concat demuxer with acrossfade filter for smooth transitions.
    """
    # Create a temporary file list for ffmpeg concat
    import tempfile
    with tempfile.NamedTemporaryFile(mode='w', suffix='.txt', delete=False) as f:
        concat_file = Path(f.name)
        for audio_file in audio_files:
            f.write(f"file '{audio_file.absolute()}'\n")

    try:
        if crossfade_ms == 0:
            # No crossfade: simple concat
            cmd = [
                'ffmpeg',
                '-f', 'concat',
                '-safe', '0',
                '-i', str(concat_file),
                '-ar', str(target_sample_rate),
                '-ac', str(target_channels),
                '-y',
                str(output_path)
            ]
        else:
            # With crossfade: use acrossfade filter
            shortest_duration_ms = min(
                get_audio_info(audio_file).duration_ms for audio_file in audio_files
            )
            effective_crossfade_ms = min(crossfade_ms, shortest_duration_ms)

            # Build complex filter for crossfading
            filter_complex = _build_crossfade_filter(
                num_files=len(audio_files),
                crossfade_ms=effective_crossfade_ms
            )

            cmd = ['ffmpeg']
            for audio_file in audio_files:
                cmd.extend(['-i', str(audio_file)])
            cmd.extend([
                '-filter_complex', filter_complex,
                '-map', '[out]',
                '-ar', str(target_sample_rate),
                '-ac', str(target_channels),
                '-y',
                str(output_path)
            ])

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True
        )

        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg concatenation failed: {result.stderr}")

        # Get output duration
        info = get_audio_info(output_path)

        return ConcatenationResult(
            success=True,
            output_path=output_path,
            total_duration_ms=info.duration_ms
        )

    finally:
        # Clean up temp file
        if concat_file.exists():
            concat_file.unlink()


def _build_crossfade_filter(num_files: int, crossfade_ms: int) -> str:
    """Build ffmpeg crossfade filter string.

    Args:
        num_files: Number of audio files to concatenate
        crossfade_ms: Crossfade duration in milliseconds

    Returns:
        Filter complex string for ffmpeg

    Example for 3 files with 50ms crossfade:
        [0:a][1:a]acrossfade=d=0.05[a01];[a01][2:a]acrossfade=d=0.05[out]
    """
    if num_files == 1:
        return "[0:a]anull[out]"

    crossfade_s = crossfade_ms / 1000.0
    filter_parts = []

    # First crossfade
    first_output = "out" if num_files == 2 else "a01"
    filter_parts.append(f"[0:a][1:a]acrossfade=d={crossfade_s}[{first_output}]")

    # Subsequent crossfades
    for i in range(2, num_files):
        prev_label = f"a0{i-1}" if i == 2 else f"a0{i-1}"
        curr_label = f"a0{i}" if i < num_files - 1 else "out"
        filter_parts.append(f"[{prev_label}][{i}:a]acrossfade=d={crossfade_s}[{curr_label}]")

    return ";".join(filter_parts)
