"""
Scene schemas for asset composition in videos.

Defines how assets (images, videos) are composed with avatar video:
- none: Avatar only, no additional assets
- pip: Picture-in-picture (asset in corner, avatar visible)
- fullscreen: Asset covers entire frame (avatar hidden, captions visible)
"""

from enum import Enum
from typing import Optional
from pydantic import BaseModel, Field, field_validator, model_validator
from pathlib import Path


class SceneMode(str, Enum):
    """Scene composition modes.

    Only one scene per sentence allowed.
    """
    NONE = "none"  # Avatar only
    PIP = "pip"  # Picture-in-picture
    FULLSCREEN = "fullscreen"  # Asset covers frame


class PipPosition(str, Enum):
    """Preset positions for picture-in-picture."""
    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"
    CUSTOM = "custom"  # Use custom x, y coordinates


class AssetFitMode(str, Enum):
    """How to fit asset when duration doesn't match sentence."""
    LOOP = "loop"  # Loop video/image if shorter than sentence
    FREEZE = "freeze"  # Freeze last frame if shorter
    TRIM = "trim"  # Trim if longer than sentence


class PipConfig(BaseModel):
    """Picture-in-picture configuration.

    All coordinates are normalized to [0.0, 1.0]:
    - (0.0, 0.0) is top-left
    - (1.0, 1.0) is bottom-right

    Canvas size: 1080×1920 (portrait)
    """
    # Position (normalized coordinates)
    position: PipPosition = Field(
        default=PipPosition.BOTTOM_RIGHT,
        description="Preset position"
    )
    x: float = Field(
        ge=0.0,
        le=1.0,
        default=0.65,
        description="Horizontal position (0.0=left, 1.0=right)"
    )
    y: float = Field(
        ge=0.0,
        le=1.0,
        default=0.65,
        description="Vertical position (0.0=top, 1.0=bottom)"
    )

    # Size (normalized to canvas)
    width: float = Field(
        ge=0.1,
        le=0.5,
        default=0.3,
        description="Width as fraction of canvas (0.1-0.5)"
    )
    height: float = Field(
        ge=0.1,
        le=0.5,
        default=0.3,
        description="Height as fraction of canvas (0.1-0.5)"
    )

    # Border (optional styling)
    border_width: int = Field(
        ge=0,
        le=10,
        default=2,
        description="Border width in pixels"
    )
    border_color_rgb: tuple[int, int, int] = Field(
        default=(255, 255, 255),
        description="Border color (RGB)"
    )

    @model_validator(mode='after')
    def apply_position_preset(self) -> 'PipConfig':
        """Apply position preset if not custom."""
        if self.position != PipPosition.CUSTOM:
            padding = 0.05  # 5% padding from edges

            if self.position in [PipPosition.TOP_LEFT, PipPosition.BOTTOM_LEFT]:
                self.x = padding
            else:  # RIGHT
                self.x = 1.0 - self.width - padding

            if self.position in [PipPosition.TOP_LEFT, PipPosition.TOP_RIGHT]:
                self.y = padding
            else:  # BOTTOM
                self.y = 1.0 - self.height - padding

        return self

    def to_pixel_coords(self, canvas_width: int, canvas_height: int) -> dict:
        """Convert normalized coordinates to pixel coordinates.

        Args:
            canvas_width: Canvas width in pixels (e.g., 1080)
            canvas_height: Canvas height in pixels (e.g., 1920)

        Returns:
            Dict with pixel coordinates: x_px, y_px, width_px, height_px
        """
        return {
            'x_px': int(self.x * canvas_width),
            'y_px': int(self.y * canvas_height),
            'width_px': int(self.width * canvas_width),
            'height_px': int(self.height * canvas_height),
        }


class Scene(BaseModel):
    """Scene configuration for a single sentence.

    Each sentence can have at most one scene.
    Scene duration must exactly match sentence duration.
    """
    sentence_id: str = Field(description="Sentence identifier")
    mode: SceneMode = Field(description="Scene composition mode")

    # Asset (required for pip/fullscreen, ignored for none)
    asset_path: Optional[Path] = Field(
        default=None,
        description="Path to asset file (image or video)"
    )

    # PIP configuration (required for pip mode)
    pip_config: Optional[PipConfig] = Field(
        default=None,
        description="Picture-in-picture configuration"
    )

    # Asset fitting
    fit_mode: AssetFitMode = Field(
        default=AssetFitMode.LOOP,
        description="How to fit asset duration to sentence"
    )

    @field_validator('asset_path')
    @classmethod
    def asset_required_for_modes(cls, v: Optional[Path], info) -> Optional[Path]:
        """Asset is required for pip and fullscreen modes."""
        if hasattr(info, 'data') and 'mode' in info.data:
            mode = info.data['mode']
            if mode in [SceneMode.PIP, SceneMode.FULLSCREEN]:
                if v is None:
                    raise ValueError(f"asset_path is required for mode '{mode}'")
        return v

    @field_validator('pip_config')
    @classmethod
    def pip_config_required_for_pip(cls, v: Optional[PipConfig], info) -> Optional[PipConfig]:
        """PIP config is required for pip mode."""
        if hasattr(info, 'data') and 'mode' in info.data:
            mode = info.data['mode']
            if mode == SceneMode.PIP and v is None:
                raise ValueError("pip_config is required for mode 'pip'")
        return v


class Storyboard(BaseModel):
    """Complete storyboard with scenes for all sentences.

    Constraints:
    - Each sentence has at most one scene
    - Scene duration must match sentence duration from timeline
    """
    scenes: list[Scene] = Field(
        default_factory=list,
        description="List of scenes"
    )
    canvas_width: int = Field(
        default=1080,
        description="Canvas width in pixels"
    )
    canvas_height: int = Field(
        default=1920,
        description="Canvas height in pixels"
    )

    def get_scene_for_sentence(self, sentence_id: str) -> Optional[Scene]:
        """Get scene for a specific sentence."""
        for scene in self.scenes:
            if scene.sentence_id == sentence_id:
                return scene
        return None

    def validate_unique_sentences(self) -> bool:
        """Validate that each sentence has at most one scene."""
        sentence_ids = [scene.sentence_id for scene in self.scenes]
        return len(sentence_ids) == len(set(sentence_ids))
