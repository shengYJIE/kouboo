"""Trusted project-level cover and subtitle configuration."""

from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from app.renders.cover_schemas import CoverConfig


NEW_TEMPLATE_IDS = {
    "simple_fade",
    "yellow_bounce",
    "serif_rise",
    "red_zoom",
    "cyan_slide",
    "gold_float",
}
LEGACY_TEMPLATE_IDS = {"simple_white", "yellow_outline", "white_box"}
TEMPLATE_IDS = NEW_TEMPLATE_IDS | LEGACY_TEMPLATE_IDS
RENDER_FONT_FAMILIES = {
    "Noto Sans SC",
    "Noto Serif SC",
    "ZCOOL QingKe HuangYou",
    "Ma Shan Zheng",
}
_LEGACY_POSITIONS = {"顶部": "top", "居中": "middle", "底部": "bottom"}
_UNTRUSTED_SUBTITLE_FIELDS = {
    "animation",
    "animation_duration_ms",
    "ass",
    "font",
    "font_family",
    "font_path",
    "style",
}


class InvalidProjectVisualError(ValueError):
    """Project visual configuration is invalid or untrusted."""


class SubtitleProjectConfig(BaseModel):
    """User-adjustable subtitle fields; template internals stay Worker-owned."""

    enabled: bool = True
    template: Literal[
        "simple_fade",
        "yellow_bounce",
        "serif_rise",
        "red_zoom",
        "cyan_slide",
        "gold_float",
        "simple_white",
        "yellow_outline",
        "white_box",
    ] = "simple_white"
    font_size: int = Field(default=48, ge=24, le=120)
    color_value: int = Field(default=0xFFFFFFFF, strict=True, ge=0, le=0xFFFFFFFF)
    position: Literal["top", "middle", "bottom"] = "bottom"

    model_config = ConfigDict(extra="ignore")

    @model_validator(mode="before")
    @classmethod
    def reject_worker_owned_fields(cls, value: Any) -> Any:
        if isinstance(value, dict) and _UNTRUSTED_SUBTITLE_FIELDS.intersection(value):
            raise ValueError("subtitle contains Worker-owned fields")
        return value

    @field_validator("position", mode="before")
    @classmethod
    def normalize_position(cls, value: Any) -> Any:
        return _LEGACY_POSITIONS.get(value, value)


def sanitize_project_visuals(config: dict[str, Any]) -> dict[str, Any]:
    """Validate and return only trusted visual settings from a project config."""

    try:
        sanitized: dict[str, Any] = {}
        if config.get("cover") is not None:
            cover = CoverConfig.model_validate(config["cover"])
            if (
                cover.title_font_family not in RENDER_FONT_FAMILIES
                or cover.subtitle_font_family not in RENDER_FONT_FAMILIES
            ):
                raise InvalidProjectVisualError("cover font family is not bundled")
            if not 0.05 <= cover.title_x <= 0.95 or not 0.05 <= cover.title_y <= 0.95:
                raise InvalidProjectVisualError(
                    "cover title coordinates are outside the safe area"
                )
            sanitized["cover"] = cover.model_dump(mode="json")
        if config.get("subtitle") is not None:
            sanitized["subtitle"] = SubtitleProjectConfig.model_validate(
                config["subtitle"]
            ).model_dump(mode="json")
        return sanitized
    except InvalidProjectVisualError:
        raise
    except (TypeError, ValueError, ValidationError) as exc:
        raise InvalidProjectVisualError("invalid project visual configuration") from exc
