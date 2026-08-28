"""
Caption style presets for common use cases.

Provides ready-to-use caption styles that users can select from:
- Douyin-style (bold, white text with black stroke, bottom position)
- Minimal (simple white text, no background)
- Boxed (text with semi-transparent background)
- Elegant (serif font with subtle styling)
"""

from app.renders.caption_schemas import (
    CaptionStyle,
    CaptionColor,
    FontFamily,
    VerticalPosition,
    HorizontalAlign,
    AnimationPreset,
)


def get_douyin_preset() -> CaptionStyle:
    """Douyin/TikTok style captions.

    Characteristics:
    - Large, bold white text
    - Thick black stroke for readability
    - Bottom center position
    - Fade-in animation
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SANS_SC,
        font_size=56,
        text_color=CaptionColor.white(),
        stroke_color=CaptionColor.black(),
        stroke_width=4,
        background_enabled=False,
        vertical_position=VerticalPosition.BOTTOM,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.85,
        animation=AnimationPreset.FADE_IN,
        animation_duration_ms=300,
    )


def get_minimal_preset() -> CaptionStyle:
    """Minimal style captions.

    Characteristics:
    - Clean white text
    - Thin black stroke
    - No background
    - Bottom center position
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SANS_SC,
        font_size=48,
        text_color=CaptionColor.white(),
        stroke_color=CaptionColor.black(),
        stroke_width=2,
        background_enabled=False,
        vertical_position=VerticalPosition.BOTTOM,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.85,
        animation=AnimationPreset.FADE_IN,
        animation_duration_ms=200,
    )


def get_boxed_preset() -> CaptionStyle:
    """Boxed style captions.

    Characteristics:
    - White text
    - Semi-transparent black background box
    - No stroke (background provides contrast)
    - Bottom center position
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SANS_SC,
        font_size=48,
        text_color=CaptionColor.white(),
        stroke_color=CaptionColor.transparent(),
        stroke_width=0,
        background_enabled=True,
        background_color=CaptionColor(r=0, g=0, b=0, a=0.7),
        background_padding=15,
        vertical_position=VerticalPosition.BOTTOM,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.85,
        animation=AnimationPreset.FADE_IN,
        animation_duration_ms=300,
    )


def get_elegant_preset() -> CaptionStyle:
    """Elegant serif style captions.

    Characteristics:
    - Serif font for formal feel
    - Subtle styling
    - Light background box
    - Bottom center position
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SERIF_SC,
        font_size=44,
        text_color=CaptionColor(r=240, g=240, b=240, a=1.0),
        stroke_color=CaptionColor(r=50, g=50, b=50, a=0.8),
        stroke_width=1,
        background_enabled=True,
        background_color=CaptionColor(r=20, g=20, b=20, a=0.5),
        background_padding=12,
        vertical_position=VerticalPosition.BOTTOM,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.88,
        animation=AnimationPreset.FADE_IN,
        animation_duration_ms=400,
    )


def get_top_preset() -> CaptionStyle:
    """Top-positioned captions.

    Useful when bottom of frame has important content.
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SANS_SC,
        font_size=48,
        text_color=CaptionColor.white(),
        stroke_color=CaptionColor.black(),
        stroke_width=3,
        background_enabled=False,
        vertical_position=VerticalPosition.TOP,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.15,
        animation=AnimationPreset.SLIDE_DOWN,
        animation_duration_ms=300,
    )


def get_middle_preset() -> CaptionStyle:
    """Middle-positioned captions.

    For dramatic effect or when top and bottom are occupied.
    """
    return CaptionStyle(
        font_family=FontFamily.NOTO_SANS_SC,
        font_size=52,
        text_color=CaptionColor.white(),
        stroke_color=CaptionColor.black(),
        stroke_width=4,
        background_enabled=True,
        background_color=CaptionColor(r=0, g=0, b=0, a=0.6),
        background_padding=20,
        vertical_position=VerticalPosition.MIDDLE,
        horizontal_align=HorizontalAlign.CENTER,
        x=0.5,
        y=0.5,
        animation=AnimationPreset.FADE_IN,
        animation_duration_ms=400,
    )


# Preset registry
PRESETS = {
    "douyin": get_douyin_preset,
    "minimal": get_minimal_preset,
    "boxed": get_boxed_preset,
    "elegant": get_elegant_preset,
    "top": get_top_preset,
    "middle": get_middle_preset,
}


def get_preset(name: str) -> CaptionStyle:
    """Get a caption style preset by name.

    Args:
        name: Preset name (douyin, minimal, boxed, elegant, top, middle)

    Returns:
        CaptionStyle instance

    Raises:
        KeyError: If preset name is not found
    """
    if name not in PRESETS:
        available = ", ".join(PRESETS.keys())
        raise KeyError(f"Unknown preset '{name}'. Available presets: {available}")

    return PRESETS[name]()


def list_presets() -> list[str]:
    """List all available preset names."""
    return list(PRESETS.keys())
