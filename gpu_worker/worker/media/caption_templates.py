"""Trusted whole-caption visual templates."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CaptionTemplate:
    id: str
    dynamic: bool
    font_family: str
    text_color_rgb: tuple[int, int, int] = (255, 255, 255)
    text_color_alpha: float = 1.0
    stroke_color_rgb: tuple[int, int, int] = (0, 0, 0)
    stroke_width: int = 3
    background_enabled: bool = False
    background_color_rgb: tuple[int, int, int] = (0, 0, 0)
    background_alpha: float = 0.0
    background_padding: int = 0
    shadow_enabled: bool = False
    shadow_color_rgb: tuple[int, int, int] = (0, 0, 0)
    shadow_alpha: float = 1.0
    shadow_offset: int = 3
    enter_animation: str = "none"
    enter_duration_ms: int = 0
    exit_animation: str = "none"
    exit_duration_ms: int = 0
    allow_user_color: bool = True


TEMPLATES = {
    "simple_fade": CaptionTemplate(
        "simple_fade",
        dynamic=True,
        font_family="Noto Sans SC",
        enter_animation="fade_in",
        enter_duration_ms=220,
        exit_animation="fade_out",
        exit_duration_ms=180,
    ),
    "yellow_bounce": CaptionTemplate(
        "yellow_bounce",
        dynamic=True,
        font_family="ZCOOL QingKe HuangYou",
        text_color_rgb=(255, 224, 68),
        enter_animation="bounce",
        enter_duration_ms=280,
        exit_animation="zoom_out",
        exit_duration_ms=180,
    ),
    "serif_rise": CaptionTemplate(
        "serif_rise",
        dynamic=True,
        font_family="Noto Serif SC",
        text_color_rgb=(24, 24, 24),
        stroke_width=0,
        background_enabled=True,
        background_color_rgb=(255, 255, 255),
        background_alpha=0.92,
        background_padding=14,
        enter_animation="rise",
        enter_duration_ms=260,
        exit_animation="float_up",
        exit_duration_ms=220,
    ),
    "red_zoom": CaptionTemplate(
        "red_zoom",
        dynamic=True,
        font_family="ZCOOL QingKe HuangYou",
        stroke_width=0,
        background_enabled=True,
        background_color_rgb=(214, 31, 50),
        background_alpha=0.95,
        background_padding=16,
        enter_animation="zoom",
        enter_duration_ms=240,
        exit_animation="zoom_out",
        exit_duration_ms=180,
    ),
    "cyan_slide": CaptionTemplate(
        "cyan_slide",
        dynamic=True,
        font_family="Noto Sans SC",
        text_color_rgb=(52, 231, 235),
        stroke_color_rgb=(5, 34, 70),
        stroke_width=4,
        enter_animation="slide_left",
        enter_duration_ms=260,
        exit_animation="slide_left",
        exit_duration_ms=220,
    ),
    "gold_float": CaptionTemplate(
        "gold_float",
        dynamic=True,
        font_family="Ma Shan Zheng",
        text_color_rgb=(245, 196, 81),
        stroke_width=1,
        shadow_enabled=True,
        shadow_color_rgb=(22, 18, 12),
        shadow_alpha=0.85,
        shadow_offset=4,
        enter_animation="float_up",
        enter_duration_ms=280,
        exit_animation="float_up",
        exit_duration_ms=240,
    ),
    "simple_white": CaptionTemplate(
        "simple_white",
        dynamic=False,
        font_family="Noto Sans CJK SC",
    ),
    "yellow_outline": CaptionTemplate(
        "yellow_outline",
        dynamic=False,
        font_family="Noto Sans CJK SC",
        text_color_rgb=(255, 221, 0),
        allow_user_color=False,
    ),
    "white_box": CaptionTemplate(
        "white_box",
        dynamic=False,
        font_family="Noto Sans CJK SC",
        background_enabled=True,
    ),
}


def resolve_template(template_id: str) -> CaptionTemplate:
    try:
        return TEMPLATES[template_id]
    except KeyError as exc:
        raise ValueError(f"unknown subtitle template: {template_id}") from exc
