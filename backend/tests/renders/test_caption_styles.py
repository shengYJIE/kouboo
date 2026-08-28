"""
Caption style schema and preset tests.

Requirements from implementation plan:
1. Style schema ranges, font whitelist, and normalized coordinates
2. Missing fonts must use deterministic fallback and log warning
3. M3b: bold, italic, underline, shadow fields with backward-compatible defaults
"""

import pytest
from app.renders.caption_schemas import (
    CaptionStyle,
    CaptionColor,
    FontFamily,
    VerticalPosition,
    HorizontalAlign,
    AnimationPreset,
    SentenceCaption,
    CaptionTrack,
)
from app.renders.caption_presets import (
    get_preset,
    list_presets,
)


class TestCaptionColor:
    """Test color specification."""

    def test_color_range_validation(self):
        """RGB values must be in [0, 255], alpha in [0.0, 1.0]."""
        # Valid
        color = CaptionColor(r=128, g=64, b=192, a=0.5)
        assert color.r == 128
        assert color.g == 64
        assert color.b == 192
        assert color.a == 0.5

        # Invalid RGB
        with pytest.raises(Exception):  # Pydantic validation error
            CaptionColor(r=-1, g=0, b=0, a=1.0)

        with pytest.raises(Exception):
            CaptionColor(r=256, g=0, b=0, a=1.0)

        # Invalid alpha
        with pytest.raises(Exception):
            CaptionColor(r=0, g=0, b=0, a=-0.1)

        with pytest.raises(Exception):
            CaptionColor(r=0, g=0, b=0, a=1.1)

    def test_color_presets(self):
        """Test color preset constructors."""
        white = CaptionColor.white()
        assert white.r == 255
        assert white.g == 255
        assert white.b == 255
        assert white.a == 1.0

        black = CaptionColor.black()
        assert black.r == 0
        assert black.g == 0
        assert black.b == 0

        transparent = CaptionColor.transparent()
        assert transparent.a == 0.0

    def test_color_to_hex(self):
        """Test hex conversion."""
        color = CaptionColor(r=255, g=128, b=64, a=1.0)
        assert color.to_hex() == "#ff8040"

        color = CaptionColor(r=0, g=0, b=0, a=0.5)
        assert color.to_hex() == "#000000"

    def test_color_to_rgba(self):
        """Test RGBA CSS string conversion."""
        color = CaptionColor(r=255, g=128, b=64, a=0.8)
        assert color.to_rgba() == "rgba(255,128,64,0.8)"


class TestCaptionStyle:
    """Test caption style schema."""

    def test_default_style(self):
        """Default style uses safe values."""
        style = CaptionStyle()

        assert style.font_family == FontFamily.NOTO_SANS_SC
        assert style.font_size == 48
        assert style.stroke_width == 2
        assert not style.background_enabled
        assert style.vertical_position == VerticalPosition.BOTTOM
        assert style.horizontal_align == HorizontalAlign.CENTER

    def test_default_m3b_style_fields(self):
        """M3b: Default style includes backward-compatible text style defaults."""
        style = CaptionStyle()

        # Text styles default to False
        assert style.bold is False
        assert style.italic is False
        assert style.underline is False

        # Shadow defaults
        assert style.shadow_enabled is False
        assert style.shadow_color == CaptionColor.black()
        assert style.shadow_offset == 3

    def test_bold_italic_underline_flags(self):
        """M3b: Bold, italic, underline flags can be enabled."""
        style = CaptionStyle(bold=True, italic=True, underline=True)

        assert style.bold is True
        assert style.italic is True
        assert style.underline is True

    def test_shadow_configuration(self):
        """M3b: Shadow can be enabled with color and offset."""
        shadow_color = CaptionColor(r=64, g=64, b=64, a=0.8)
        style = CaptionStyle(
            shadow_enabled=True,
            shadow_color=shadow_color,
            shadow_offset=5
        )

        assert style.shadow_enabled is True
        assert style.shadow_color.r == 64
        assert style.shadow_color.g == 64
        assert style.shadow_color.b == 64
        assert style.shadow_offset == 5

    def test_shadow_offset_range(self):
        """M3b: Shadow offset must be in [0, 20]."""
        # Valid bounds
        style = CaptionStyle(shadow_offset=0)
        assert style.shadow_offset == 0

        style = CaptionStyle(shadow_offset=20)
        assert style.shadow_offset == 20

        # Invalid bounds
        with pytest.raises(Exception):
            CaptionStyle(shadow_offset=-1)

        with pytest.raises(Exception):
            CaptionStyle(shadow_offset=21)

    def test_font_whitelist(self):
        """Font family is limited to whitelist."""
        # Valid fonts
        for font in FontFamily:
            style = CaptionStyle(font_family=font)
            assert style.font_family == font

        # Invalid font (not in enum) would fail at Pydantic validation

    def test_normalized_coordinates(self):
        """Coordinates must be in [0.0, 1.0]."""
        # Valid - use CUSTOM vertical position to test exact y values
        style = CaptionStyle(x=0.0, y=0.0, vertical_position=VerticalPosition.CUSTOM)
        assert style.x == 0.0
        assert style.y == 0.0

        style = CaptionStyle(x=1.0, y=1.0, vertical_position=VerticalPosition.CUSTOM)
        assert style.x == 1.0
        assert style.y == 1.0

        style = CaptionStyle(x=0.5, y=0.5, vertical_position=VerticalPosition.CUSTOM)
        assert style.x == 0.5
        assert style.y == 0.5

        # Invalid
        with pytest.raises(Exception):  # Pydantic validation error
            CaptionStyle(x=-0.1)

        with pytest.raises(Exception):
            CaptionStyle(x=1.1)

        with pytest.raises(Exception):
            CaptionStyle(y=-0.1, vertical_position=VerticalPosition.CUSTOM)

        with pytest.raises(Exception):
            CaptionStyle(y=1.1, vertical_position=VerticalPosition.CUSTOM)

    def test_font_size_range(self):
        """Font size must be in [12, 120]."""
        # Valid
        style = CaptionStyle(font_size=12)
        assert style.font_size == 12

        style = CaptionStyle(font_size=120)
        assert style.font_size == 120

        # Invalid
        with pytest.raises(Exception):
            CaptionStyle(font_size=11)

        with pytest.raises(Exception):
            CaptionStyle(font_size=121)

    def test_stroke_width_range(self):
        """Stroke width must be in [0, 10]."""
        # Valid
        style = CaptionStyle(stroke_width=0)
        assert style.stroke_width == 0

        style = CaptionStyle(stroke_width=10)
        assert style.stroke_width == 10

        # Invalid
        with pytest.raises(Exception):
            CaptionStyle(stroke_width=-1)

        with pytest.raises(Exception):
            CaptionStyle(stroke_width=11)

    def test_background_padding_range(self):
        """Background padding must be in [0, 50]."""
        # Valid
        style = CaptionStyle(background_padding=0)
        assert style.background_padding == 0

        style = CaptionStyle(background_padding=50)
        assert style.background_padding == 50

        # Invalid
        with pytest.raises(Exception):
            CaptionStyle(background_padding=-1)

        with pytest.raises(Exception):
            CaptionStyle(background_padding=51)

    def test_animation_duration_range(self):
        """Animation duration must be in [0, 2000]."""
        # Valid
        style = CaptionStyle(animation_duration_ms=0)
        assert style.animation_duration_ms == 0

        style = CaptionStyle(animation_duration_ms=2000)
        assert style.animation_duration_ms == 2000

        # Invalid
        with pytest.raises(Exception):
            CaptionStyle(animation_duration_ms=-1)

        with pytest.raises(Exception):
            CaptionStyle(animation_duration_ms=2001)


class TestSentenceCaption:
    """Test sentence caption model."""

    def test_valid_caption(self):
        """Valid caption with text and sentence ID."""
        caption = SentenceCaption(
            sentence_id="s1",
            text="Hello world"
        )

        assert caption.sentence_id == "s1"
        assert caption.text == "Hello world"
        assert caption.style.font_family == FontFamily.NOTO_SANS_SC  # Default

    def test_empty_text_rejected(self):
        """Empty caption text is rejected."""
        with pytest.raises(Exception):  # Pydantic validation error
            SentenceCaption(sentence_id="s1", text="")

        with pytest.raises(Exception):
            SentenceCaption(sentence_id="s1", text="   ")

    def test_custom_style_override(self):
        """Caption can override default style."""
        custom_style = CaptionStyle(
            font_size=72,
            text_color=CaptionColor(r=255, g=0, b=0, a=1.0)
        )

        caption = SentenceCaption(
            sentence_id="s1",
            text="Custom",
            style=custom_style
        )

        assert caption.style.font_size == 72
        assert caption.style.text_color.r == 255


class TestCaptionTrack:
    """Test caption track model."""

    def test_empty_track(self):
        """Empty caption track is valid."""
        track = CaptionTrack()
        assert len(track.captions) == 0

    def test_track_with_captions(self):
        """Track with multiple captions."""
        track = CaptionTrack(
            captions=[
                SentenceCaption(sentence_id="s1", text="First"),
                SentenceCaption(sentence_id="s2", text="Second"),
                SentenceCaption(sentence_id="s3", text="Third"),
            ]
        )

        assert len(track.captions) == 3

    def test_get_caption_for_sentence(self):
        """Retrieve caption by sentence ID."""
        track = CaptionTrack(
            captions=[
                SentenceCaption(sentence_id="s1", text="First"),
                SentenceCaption(sentence_id="s2", text="Second"),
            ]
        )

        caption = track.get_caption_for_sentence("s1")
        assert caption is not None
        assert caption.text == "First"

        caption = track.get_caption_for_sentence("s2")
        assert caption is not None
        assert caption.text == "Second"

        caption = track.get_caption_for_sentence("s999")
        assert caption is None


class TestCaptionPresets:
    """Test caption presets."""

    def test_list_presets(self):
        """List all available presets."""
        presets = list_presets()

        assert "douyin" in presets
        assert "minimal" in presets
        assert "boxed" in presets
        assert "elegant" in presets
        assert "top" in presets
        assert "middle" in presets

    def test_get_preset_douyin(self):
        """Douyin preset has expected properties."""
        style = get_preset("douyin")

        assert style.font_size == 56
        assert style.stroke_width == 4
        assert style.vertical_position == VerticalPosition.BOTTOM
        assert style.animation == AnimationPreset.FADE_IN

    def test_get_preset_minimal(self):
        """Minimal preset has minimal styling."""
        style = get_preset("minimal")

        assert style.stroke_width == 2
        assert not style.background_enabled

    def test_get_preset_boxed(self):
        """Boxed preset has background."""
        style = get_preset("boxed")

        assert style.background_enabled
        assert style.stroke_width == 0

    def test_get_preset_elegant(self):
        """Elegant preset uses serif font."""
        style = get_preset("elegant")

        assert style.font_family == FontFamily.NOTO_SERIF_SC
        assert style.background_enabled

    def test_get_preset_top(self):
        """Top preset is positioned at top."""
        style = get_preset("top")

        assert style.vertical_position == VerticalPosition.TOP

    def test_get_preset_middle(self):
        """Middle preset is positioned in middle."""
        style = get_preset("middle")

        assert style.vertical_position == VerticalPosition.MIDDLE

    def test_get_preset_unknown(self):
        """Unknown preset raises KeyError."""
        with pytest.raises(KeyError) as exc_info:
            get_preset("nonexistent")

        assert "nonexistent" in str(exc_info.value)

    def test_all_presets_in_registry(self):
        """All presets in registry are callable."""
        for preset_name in list_presets():
            style = get_preset(preset_name)
            assert isinstance(style, CaptionStyle)
