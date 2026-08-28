"""
Caption style schemas and validation.

Defines the data structures for customizable subtitle styles with:
- Font selection from whitelist
- Normalized coordinates (0.0-1.0)
- Color, stroke, and background styling
- Position and animation presets
"""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator


class FontFamily(str, Enum):
    """Whitelisted fonts for caption rendering.

    Limited to widely available fonts to ensure consistent rendering
    across different systems and to have known fallback behavior.
    """
    # Sans-serif fonts
    NOTO_SANS_SC = "Noto Sans SC"  # Default, excellent CJK support
    ARIAL = "Arial"
    HELVETICA = "Helvetica"
    PINGFANG_SC = "PingFang SC"  # Apple Chinese font
    MICROSOFT_YAHEI = "Microsoft YaHei"  # Windows Chinese font

    # Serif fonts
    NOTO_SERIF_SC = "Noto Serif SC"
    TIMES_NEW_ROMAN = "Times New Roman"

    # Bundled Chinese display fonts
    ZCOOL_QINGKE_HUANGYOU = "ZCOOL QingKe HuangYou"
    MA_SHAN_ZHENG = "Ma Shan Zheng"

    # Monospace fonts
    COURIER_NEW = "Courier New"
    SOURCE_CODE_PRO = "Source Code Pro"


class VerticalPosition(str, Enum):
    """Preset vertical positions for captions."""
    TOP = "top"
    MIDDLE = "middle"
    BOTTOM = "bottom"
    CUSTOM = "custom"  # Use custom y coordinate


class HorizontalAlign(str, Enum):
    """Horizontal text alignment."""
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"


class AnimationPreset(str, Enum):
    """Caption entrance animation presets."""
    NONE = "none"
    FADE_IN = "fade_in"
    SLIDE_UP = "slide_up"
    SLIDE_DOWN = "slide_down"
    SLIDE_LEFT = "slide_left"
    SLIDE_RIGHT = "slide_right"
    BOUNCE = "bounce"
    ZOOM = "zoom"
    FLOAT_UP = "float_up"


class CaptionColor(BaseModel):
    """RGBA color specification.

    All values are in range [0, 255] for RGB, [0.0, 1.0] for alpha.
    """
    r: int = Field(ge=0, le=255, description="Red component")
    g: int = Field(ge=0, le=255, description="Green component")
    b: int = Field(ge=0, le=255, description="Blue component")
    a: float = Field(ge=0.0, le=1.0, default=1.0, description="Alpha (opacity)")

    @classmethod
    def white(cls) -> "CaptionColor":
        """White color."""
        return cls(r=255, g=255, b=255, a=1.0)

    @classmethod
    def black(cls) -> "CaptionColor":
        """Black color."""
        return cls(r=0, g=0, b=0, a=1.0)

    @classmethod
    def transparent(cls) -> "CaptionColor":
        """Transparent color."""
        return cls(r=0, g=0, b=0, a=0.0)

    def to_hex(self) -> str:
        """Convert to hex color string."""
        return f"#{self.r:02x}{self.g:02x}{self.b:02x}"

    def to_rgba(self) -> str:
        """Convert to rgba() CSS string."""
        return f"rgba({self.r},{self.g},{self.b},{self.a})"


class CaptionStyle(BaseModel):
    """Complete caption style specification.

    All spatial coordinates are normalized to [0.0, 1.0]:
    - (0.0, 0.0) is top-left
    - (1.0, 1.0) is bottom-right
    - x=0.5, y=0.5 is center
    """
    # Font
    font_family: FontFamily = Field(
        default=FontFamily.NOTO_SANS_SC,
        description="Font family from whitelist"
    )
    font_size: int = Field(
        ge=12,
        le=120,
        default=48,
        description="Font size in pixels (at 1080p reference)"
    )
    bold: bool = Field(
        default=False,
        description="Bold text weight"
    )
    italic: bool = Field(
        default=False,
        description="Italic text style"
    )
    underline: bool = Field(
        default=False,
        description="Underline text decoration"
    )

    # Colors
    text_color: CaptionColor = Field(
        default_factory=CaptionColor.white,
        description="Text color"
    )
    stroke_color: CaptionColor = Field(
        default_factory=CaptionColor.black,
        description="Stroke/outline color"
    )
    stroke_width: int = Field(
        ge=0,
        le=10,
        default=2,
        description="Stroke width in pixels"
    )

    # Shadow
    shadow_enabled: bool = Field(
        default=False,
        description="Whether to draw text shadow"
    )
    shadow_color: CaptionColor = Field(
        default_factory=CaptionColor.black,
        description="Shadow color"
    )
    shadow_offset: int = Field(
        ge=0,
        le=20,
        default=3,
        description="Shadow offset in pixels"
    )

    # Background
    background_enabled: bool = Field(
        default=False,
        description="Whether to draw background box"
    )
    background_color: CaptionColor = Field(
        default_factory=lambda: CaptionColor(r=0, g=0, b=0, a=0.6),
        description="Background box color"
    )
    background_padding: int = Field(
        ge=0,
        le=50,
        default=10,
        description="Padding around text in pixels"
    )

    # Position (normalized coordinates 0.0-1.0)
    vertical_position: VerticalPosition = Field(
        default=VerticalPosition.BOTTOM,
        description="Preset vertical position"
    )
    horizontal_align: HorizontalAlign = Field(
        default=HorizontalAlign.CENTER,
        description="Horizontal alignment"
    )
    x: float = Field(
        ge=0.0,
        le=1.0,
        default=0.5,
        description="Horizontal position (0.0=left, 1.0=right)"
    )
    y: float = Field(
        ge=0.0,
        le=1.0,
        default=0.85,
        description="Vertical position (0.0=top, 1.0=bottom)"
    )

    # Animation
    animation: AnimationPreset = Field(
        default=AnimationPreset.FADE_IN,
        description="Entrance animation preset"
    )
    animation_duration_ms: int = Field(
        ge=0,
        le=2000,
        default=300,
        description="Animation duration in milliseconds"
    )

    @field_validator('y')
    @classmethod
    def apply_vertical_position_preset(cls, v: float, info) -> float:
        """Apply vertical position preset if not custom.

        Only apply preset if y was not explicitly provided and vertical_position is set.
        """
        # If the user explicitly provided y and vertical_position is CUSTOM,
        # or if vertical_position wasn't provided, use the provided y value
        if hasattr(info, 'data') and 'vertical_position' in info.data:
            preset = info.data['vertical_position']
            # Only apply preset if vertical_position is not CUSTOM
            if preset != VerticalPosition.CUSTOM:
                if preset == VerticalPosition.TOP:
                    return 0.15
                elif preset == VerticalPosition.MIDDLE:
                    return 0.5
                elif preset == VerticalPosition.BOTTOM:
                    return 0.85
        return v


class SentenceCaption(BaseModel):
    """Caption configuration for a single sentence.

    Timing is derived from the timeline - captions appear exactly
    when their sentence starts and disappear when it ends.
    """
    sentence_id: str = Field(description="Sentence identifier")
    text: str = Field(description="Caption text to display")
    style: CaptionStyle = Field(
        default_factory=CaptionStyle,
        description="Style override for this caption"
    )

    @field_validator('text')
    @classmethod
    def text_not_empty(cls, v: str) -> str:
        """Ensure caption text is not empty."""
        if not v or not v.strip():
            raise ValueError("Caption text cannot be empty")
        return v


class CaptionTrack(BaseModel):
    """Complete caption track for a video project.

    Captions are synchronized to sentence boundaries from the timeline.
    """
    captions: list[SentenceCaption] = Field(
        default_factory=list,
        description="List of sentence captions"
    )
    default_style: CaptionStyle = Field(
        default_factory=CaptionStyle,
        description="Default style applied to all captions unless overridden"
    )

    def get_caption_for_sentence(self, sentence_id: str) -> Optional[SentenceCaption]:
        """Get caption for a specific sentence."""
        for caption in self.captions:
            if caption.sentence_id == sentence_id:
                return caption
        return None
