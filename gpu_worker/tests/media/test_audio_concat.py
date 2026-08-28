"""
Audio concatenation tests.

Requirements from implementation plan:
1. Test sample rate unification
2. Test fade-in/fade-out boundaries
3. Test final audio track duration matches timeline
"""

import pytest
import shutil
import wave
from pathlib import Path
from tests.fixtures.media_generator import generate_test_audio


requires_ffmpeg = pytest.mark.skipif(
    shutil.which("ffmpeg") is None,
    reason="FFmpeg not available",
)


class TestAudioConcatContract:
    """Contract tests for audio concatenation."""

    def test_empty_audio_list(self):
        """Empty audio list returns empty result."""
        from worker.media.audio_concat import concatenate_audio

        result = concatenate_audio(
            audio_files=[],
            output_path=Path("output.wav"),
            target_sample_rate=16000
        )

        assert result.success is False
        assert "no audio files" in result.error.lower()

    @requires_ffmpeg
    def test_single_audio_file(self, tmp_path):
        """Single audio file is copied with sample rate conversion."""
        from worker.media.audio_concat import concatenate_audio, get_audio_info

        # Generate 44.1 kHz stereo input to verify conversion
        audio_file = tmp_path / "test_audio.wav"
        generate_test_audio(audio_file, duration_ms=1000, sample_rate=44100, channels=2)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=[audio_file],
            output_path=output_path,
            target_sample_rate=16000
        )

        assert result.success is True
        assert result.output_path.exists()
        assert result.total_duration_ms > 0

        # Verify output is 16 kHz mono
        info = get_audio_info(result.output_path)
        assert info.sample_rate == 16000
        assert info.channels == 1

    @requires_ffmpeg
    def test_multiple_audio_files(self, tmp_path):
        """Multiple audio files are concatenated in order."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = []
        for index, frequency in enumerate((330, 440, 550)):
            audio_file = tmp_path / f"audio_{index}.wav"
            generate_test_audio(
                audio_file,
                duration_ms=500,
                sample_rate=16000,
                frequency=frequency,
            )
            audio_files.append(audio_file)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            crossfade_ms=0,
        )

        assert result.success is True
        assert result.output_path.exists()

        with wave.open(str(result.output_path), "rb") as output_wav:
            output_frames = output_wav.readframes(output_wav.getnframes())

        input_frames = []
        for audio_file in audio_files:
            with wave.open(str(audio_file), "rb") as input_wav:
                input_frames.append(input_wav.readframes(input_wav.getnframes()))

        assert output_frames == b"".join(input_frames)


class TestSampleRateUnification:
    """Test sample rate conversion and unification."""

    @requires_ffmpeg
    def test_mixed_sample_rates(self, tmp_path):
        """Audio files with different sample rates are unified."""
        from worker.media.audio_concat import concatenate_audio, get_audio_info

        # Create audio files with different sample rates
        audio_files = [
            tmp_path / "audio_44100.wav",
            tmp_path / "audio_16000.wav",
            tmp_path / "audio_22050.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=300, sample_rate=44100)
        generate_test_audio(audio_files[1], duration_ms=300, sample_rate=16000)
        generate_test_audio(audio_files[2], duration_ms=300, sample_rate=22050)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000
        )

        assert result.success is True
        # Verify output is 16000 Hz
        info = get_audio_info(result.output_path)
        assert info.sample_rate == 16000

    def test_default_sample_rate(self):
        """Default sample rate is 16000 Hz (for LstmSync compatibility)."""
        from worker.media.audio_concat import concatenate_audio
        import inspect

        # M3b: Check the actual default value using signature inspection
        sig = inspect.signature(concatenate_audio)
        target_sample_rate_param = sig.parameters["target_sample_rate"]
        assert target_sample_rate_param.default == 16000


class TestFadeInOut:
    """Test fade-in and fade-out at sentence boundaries."""

    def test_two_file_crossfade_has_output_label(self):
        from worker.media.audio_concat import _build_crossfade_filter

        assert _build_crossfade_filter(2, 50).endswith("[out]")

    @requires_ffmpeg
    def test_crossfade_between_sentences(self, tmp_path):
        """Sentences have crossfade at boundaries to avoid clicks."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = [
            tmp_path / "sentence1.wav",
            tmp_path / "sentence2.wav",
        ]
        for audio_file in audio_files:
            generate_test_audio(audio_file, duration_ms=500, sample_rate=16000)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            crossfade_ms=50  # 50ms crossfade
        )

        assert result.success is True

    @requires_ffmpeg
    def test_no_crossfade_option(self, tmp_path):
        """Can disable crossfade if needed."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = [
            tmp_path / "sentence1.wav",
            tmp_path / "sentence2.wav",
        ]
        for audio_file in audio_files:
            generate_test_audio(audio_file, duration_ms=500, sample_rate=16000)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            crossfade_ms=0  # No crossfade
        )

        assert result.success is True


class TestDurationAccuracy:
    """Test that output duration matches timeline expectations."""

    @requires_ffmpeg
    def test_output_duration_matches_input_sum(self, tmp_path):
        """Output audio duration equals sum of input durations (no crossfade)."""
        from worker.media.audio_concat import concatenate_audio, get_audio_info

        audio_files = [
            tmp_path / "audio1.wav",
            tmp_path / "audio2.wav",
            tmp_path / "audio3.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=500, sample_rate=16000)
        generate_test_audio(audio_files[1], duration_ms=700, sample_rate=16000)
        generate_test_audio(audio_files[2], duration_ms=400, sample_rate=16000)

        # Get input durations
        input_durations = [get_audio_info(f).duration_ms for f in audio_files]
        expected_total = sum(input_durations)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            crossfade_ms=0
        )

        assert result.success is True
        assert abs(result.total_duration_ms - expected_total) < 50  # FFmpeg 4.4 tolerance

    @requires_ffmpeg
    def test_duration_with_crossfade(self, tmp_path):
        """Output duration accounts for crossfade overlaps."""
        from worker.media.audio_concat import concatenate_audio, get_audio_info

        audio_files = [
            tmp_path / "audio1.wav",
            tmp_path / "audio2.wav",
            tmp_path / "audio3.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=500, sample_rate=16000)
        generate_test_audio(audio_files[1], duration_ms=700, sample_rate=16000)
        generate_test_audio(audio_files[2], duration_ms=400, sample_rate=16000)

        crossfade_ms = 50
        num_crossfades = len(audio_files) - 1

        input_durations = [get_audio_info(f).duration_ms for f in audio_files]
        expected_total = sum(input_durations) - (crossfade_ms * num_crossfades)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            crossfade_ms=crossfade_ms
        )

        assert result.success is True
        assert abs(result.total_duration_ms - expected_total) < 50  # FFmpeg 4.4 tolerance


class TestAudioInfo:
    """Test audio metadata extraction."""

    @requires_ffmpeg
    def test_get_audio_info_valid_file(self, tmp_path):
        """Get audio info from valid file."""
        from worker.media.audio_concat import get_audio_info

        audio_file = tmp_path / "test_audio.wav"
        generate_test_audio(audio_file, duration_ms=1000, sample_rate=16000, channels=1)

        info = get_audio_info(audio_file)

        assert info.duration_ms > 0
        assert info.sample_rate > 0
        assert info.channels in [1, 2]

    def test_get_audio_info_missing_file(self):
        """Get audio info from missing file raises error."""
        from worker.media.audio_concat import get_audio_info

        with pytest.raises(FileNotFoundError):
            get_audio_info(Path("nonexistent.wav"))


class TestAudioConcatEdgeCases:
    """Edge case tests."""

    @requires_ffmpeg
    def test_very_short_audio(self, tmp_path):
        """Handle very short audio segments (< 100ms)."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = [
            tmp_path / "short1.wav",
            tmp_path / "short2.wav",
            tmp_path / "short3.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=50, sample_rate=16000)
        generate_test_audio(audio_files[1], duration_ms=30, sample_rate=16000)
        generate_test_audio(audio_files[2], duration_ms=70, sample_rate=16000)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000
        )

        assert result.success is True
        assert result.total_duration_ms > 0

    @requires_ffmpeg
    def test_mono_stereo_mixed(self, tmp_path):
        """Handle mixed mono and stereo files."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = [
            tmp_path / "mono.wav",
            tmp_path / "stereo.wav",
            tmp_path / "mono2.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=300, sample_rate=16000, channels=1)
        generate_test_audio(audio_files[1], duration_ms=300, sample_rate=16000, channels=2)
        generate_test_audio(audio_files[2], duration_ms=300, sample_rate=16000, channels=1)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000,
            target_channels=1  # Convert to mono
        )

        assert result.success is True

    @requires_ffmpeg
    def test_invalid_audio_file(self, tmp_path):
        """Handle corrupted or invalid audio files."""
        from worker.media.audio_concat import concatenate_audio

        audio_files = [
            tmp_path / "valid.wav",
            tmp_path / "corrupted.wav",
            tmp_path / "valid2.wav",
        ]
        generate_test_audio(audio_files[0], duration_ms=300, sample_rate=16000)
        # Create corrupted file
        audio_files[1].write_text("not a valid wav file")
        generate_test_audio(audio_files[2], duration_ms=300, sample_rate=16000)

        output_path = tmp_path / "output.wav"
        result = concatenate_audio(
            audio_files=audio_files,
            output_path=output_path,
            target_sample_rate=16000
        )

        # Should fail gracefully
        assert result.success is False
        assert "corrupted" in result.error.lower() or "invalid" in result.error.lower()
