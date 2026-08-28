import pytest

from worker.generation import _caption_events
from worker.media.caption_templates import TEMPLATES, resolve_template


def test_template_registry_contains_six_dynamic_and_three_legacy_templates():
    assert len(TEMPLATES) == 9
    assert {template.id for template in TEMPLATES.values() if template.dynamic} == {
        "simple_fade",
        "yellow_bounce",
        "serif_rise",
        "red_zoom",
        "cyan_slide",
        "gold_float",
    }
    assert {template.id for template in TEMPLATES.values() if not template.dynamic} == {
        "simple_white",
        "yellow_outline",
        "white_box",
    }


def test_template_registry_owns_fonts_colors_and_motion():
    assert resolve_template("simple_white").enter_animation == "none"
    assert resolve_template("yellow_bounce").font_family == "ZCOOL QingKe HuangYou"
    assert resolve_template("yellow_bounce").text_color_rgb == (255, 224, 68)
    assert resolve_template("serif_rise").font_family == "Noto Serif SC"
    assert resolve_template("gold_float").font_family == "Ma Shan Zheng"
    assert resolve_template("gold_float").exit_animation == "float_up"


def test_unknown_template_is_rejected():
    with pytest.raises(ValueError, match="unknown subtitle template"):
        resolve_template("client_ass_tag")


def test_dynamic_template_applies_only_user_text_color_override():
    event = _caption_events(
        ["动态字幕。"],
        [1000],
        {
            "template": "yellow_bounce",
            "color_value": 0xFF010203,
            "font_size": 72,
        },
    )[0]

    assert event.font_family == "ZCOOL QingKe HuangYou"
    assert event.text_color_rgb == (1, 2, 3)
    assert event.stroke_color_rgb == (0, 0, 0)
    assert event.animation == "bounce"
    assert event.exit_animation == "zoom_out"


@pytest.mark.parametrize("template", ["simple_white", "yellow_outline", "white_box"])
def test_legacy_template_remains_static(template):
    event = _caption_events(
        ["旧字幕。"],
        [1000],
        {"template": template, "color_value": 0xFFFF0000},
    )[0]

    assert event.font_family == "Noto Sans CJK SC"
    assert event.animation == "none"
    assert event.exit_animation == "none"
    assert event.text_color_rgb == (
        (255, 221, 0) if template == "yellow_outline" else (255, 0, 0)
    )
    assert event.background_enabled is (template == "white_box")
