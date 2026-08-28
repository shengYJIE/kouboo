"""
Storyboard and scene schema tests.

Requirements from implementation plan:
1. Each sentence has at most one Scene
2. Modes only allow none/pip/fullscreen
3. PIP coordinates/scale must be within canvas bounds, repeatable transform to 1080×1920
"""

import pytest
from pathlib import Path
from app.projects.scene_schemas import (
    SceneMode,
    PipPosition,
    AssetFitMode,
    PipConfig,
    Scene,
    Storyboard,
)


class TestSceneMode:
    """Test scene mode enum."""

    def test_valid_modes(self):
        """Only three modes are allowed."""
        assert SceneMode.NONE == "none"
        assert SceneMode.PIP == "pip"
        assert SceneMode.FULLSCREEN == "fullscreen"

        # Verify all modes
        modes = [mode.value for mode in SceneMode]
        assert set(modes) == {"none", "pip", "fullscreen"}


class TestPipConfig:
    """Test picture-in-picture configuration."""

    def test_default_pip_config(self):
        """Default PIP config has safe values."""
        config = PipConfig()

        assert config.position == PipPosition.BOTTOM_RIGHT
        assert 0.0 <= config.x <= 1.0
        assert 0.0 <= config.y <= 1.0
        assert 0.1 <= config.width <= 0.5
        assert 0.1 <= config.height <= 0.5

    def test_normalized_coordinates(self):
        """PIP coordinates must be in [0.0, 1.0]."""
        # Valid
        config = PipConfig(
            position=PipPosition.CUSTOM,
            x=0.0,
            y=0.0,
            width=0.2,
            height=0.2
        )
        assert config.x == 0.0
        assert config.y == 0.0

        config = PipConfig(
            position=PipPosition.CUSTOM,
            x=1.0,
            y=1.0,
            width=0.2,
            height=0.2
        )
        assert config.x == 1.0
        assert config.y == 1.0

        # Invalid
        with pytest.raises(Exception):
            PipConfig(x=-0.1)

        with pytest.raises(Exception):
            PipConfig(x=1.1)

        with pytest.raises(Exception):
            PipConfig(y=-0.1)

        with pytest.raises(Exception):
            PipConfig(y=1.1)

    def test_size_range(self):
        """PIP size must be in [0.1, 0.5]."""
        # Valid
        config = PipConfig(width=0.1, height=0.1)
        assert config.width == 0.1

        config = PipConfig(width=0.5, height=0.5)
        assert config.width == 0.5

        # Invalid
        with pytest.raises(Exception):
            PipConfig(width=0.09)

        with pytest.raises(Exception):
            PipConfig(width=0.51)

        with pytest.raises(Exception):
            PipConfig(height=0.09)

        with pytest.raises(Exception):
            PipConfig(height=0.51)

    def test_position_presets(self):
        """Position presets calculate correct coordinates."""
        # Top-left
        config = PipConfig(
            position=PipPosition.TOP_LEFT,
            width=0.3,
            height=0.3
        )
        assert config.x == pytest.approx(0.05)  # padding
        assert config.y == pytest.approx(0.05)

        # Bottom-right
        config = PipConfig(
            position=PipPosition.BOTTOM_RIGHT,
            width=0.3,
            height=0.3
        )
        assert config.x == pytest.approx(0.65)  # 1.0 - 0.3 - 0.05
        assert config.y == pytest.approx(0.65)

        # Top-right
        config = PipConfig(
            position=PipPosition.TOP_RIGHT,
            width=0.25,
            height=0.25
        )
        assert config.x == pytest.approx(0.70)  # 1.0 - 0.25 - 0.05
        assert config.y == pytest.approx(0.05)

        # Bottom-left
        config = PipConfig(
            position=PipPosition.BOTTOM_LEFT,
            width=0.2,
            height=0.2
        )
        assert config.x == pytest.approx(0.05)
        assert config.y == pytest.approx(0.75)  # 1.0 - 0.2 - 0.05

    def test_to_pixel_coords(self):
        """Convert normalized coordinates to pixels for 1080×1920 canvas."""
        config = PipConfig(
            position=PipPosition.CUSTOM,
            x=0.5,
            y=0.5,
            width=0.3,
            height=0.2
        )

        # Canvas: 1080×1920
        pixels = config.to_pixel_coords(1080, 1920)

        assert pixels['x_px'] == 540  # 0.5 * 1080
        assert pixels['y_px'] == 960  # 0.5 * 1920
        assert pixels['width_px'] == 324  # 0.3 * 1080
        assert pixels['height_px'] == 384  # 0.2 * 1920

    def test_pixel_coords_repeatable(self):
        """Pixel coordinate conversion is repeatable."""
        config = PipConfig(
            position=PipPosition.BOTTOM_RIGHT,
            width=0.25,
            height=0.25
        )

        # Convert multiple times
        pixels1 = config.to_pixel_coords(1080, 1920)
        pixels2 = config.to_pixel_coords(1080, 1920)
        pixels3 = config.to_pixel_coords(1080, 1920)

        assert pixels1 == pixels2 == pixels3

    def test_border_configuration(self):
        """Border can be configured."""
        config = PipConfig(
            border_width=5,
            border_color_rgb=(255, 0, 0)
        )

        assert config.border_width == 5
        assert config.border_color_rgb == (255, 0, 0)


class TestScene:
    """Test scene model."""

    def test_scene_none_mode(self):
        """Scene with 'none' mode requires no asset."""
        scene = Scene(
            sentence_id="s1",
            mode=SceneMode.NONE
        )

        assert scene.sentence_id == "s1"
        assert scene.mode == SceneMode.NONE
        assert scene.asset_path is None

    def test_scene_pip_mode_requires_asset(self):
        """Scene with 'pip' mode requires asset_path."""
        with pytest.raises(Exception):  # Pydantic validation error
            Scene(
                sentence_id="s1",
                mode=SceneMode.PIP,
                asset_path=None  # Missing asset
            )

    def test_scene_pip_mode_requires_config(self):
        """Scene with 'pip' mode requires pip_config."""
        with pytest.raises(Exception):  # Pydantic validation error
            Scene(
                sentence_id="s1",
                mode=SceneMode.PIP,
                asset_path=Path("asset.jpg"),
                pip_config=None  # Missing config
            )

    def test_scene_pip_mode_valid(self):
        """Valid PIP scene."""
        scene = Scene(
            sentence_id="s1",
            mode=SceneMode.PIP,
            asset_path=Path("asset.jpg"),
            pip_config=PipConfig(),
            fit_mode=AssetFitMode.LOOP
        )

        assert scene.mode == SceneMode.PIP
        assert scene.asset_path == Path("asset.jpg")
        assert scene.pip_config is not None

    def test_scene_fullscreen_mode_requires_asset(self):
        """Scene with 'fullscreen' mode requires asset_path."""
        with pytest.raises(Exception):
            Scene(
                sentence_id="s1",
                mode=SceneMode.FULLSCREEN,
                asset_path=None  # Missing asset
            )

    def test_scene_fullscreen_mode_valid(self):
        """Valid fullscreen scene."""
        scene = Scene(
            sentence_id="s1",
            mode=SceneMode.FULLSCREEN,
            asset_path=Path("background.mp4"),
            fit_mode=AssetFitMode.TRIM
        )

        assert scene.mode == SceneMode.FULLSCREEN
        assert scene.asset_path == Path("background.mp4")

    def test_asset_fit_modes(self):
        """Asset fit modes are available."""
        assert AssetFitMode.LOOP == "loop"
        assert AssetFitMode.FREEZE == "freeze"
        assert AssetFitMode.TRIM == "trim"


class TestStoryboard:
    """Test storyboard model."""

    def test_empty_storyboard(self):
        """Empty storyboard is valid."""
        storyboard = Storyboard()

        assert len(storyboard.scenes) == 0
        assert storyboard.canvas_width == 1080
        assert storyboard.canvas_height == 1920

    def test_storyboard_with_scenes(self):
        """Storyboard with multiple scenes."""
        storyboard = Storyboard(
            scenes=[
                Scene(sentence_id="s1", mode=SceneMode.NONE),
                Scene(
                    sentence_id="s2",
                    mode=SceneMode.PIP,
                    asset_path=Path("asset1.jpg"),
                    pip_config=PipConfig()
                ),
                Scene(
                    sentence_id="s3",
                    mode=SceneMode.FULLSCREEN,
                    asset_path=Path("asset2.mp4")
                ),
            ]
        )

        assert len(storyboard.scenes) == 3

    def test_get_scene_for_sentence(self):
        """Retrieve scene by sentence ID."""
        storyboard = Storyboard(
            scenes=[
                Scene(sentence_id="s1", mode=SceneMode.NONE),
                Scene(
                    sentence_id="s2",
                    mode=SceneMode.PIP,
                    asset_path=Path("asset.jpg"),
                    pip_config=PipConfig()
                ),
            ]
        )

        scene = storyboard.get_scene_for_sentence("s1")
        assert scene is not None
        assert scene.sentence_id == "s1"

        scene = storyboard.get_scene_for_sentence("s2")
        assert scene is not None
        assert scene.sentence_id == "s2"

        scene = storyboard.get_scene_for_sentence("s999")
        assert scene is None

    def test_validate_unique_sentences(self):
        """Each sentence should have at most one scene."""
        # Valid: unique sentences
        storyboard = Storyboard(
            scenes=[
                Scene(sentence_id="s1", mode=SceneMode.NONE),
                Scene(sentence_id="s2", mode=SceneMode.NONE),
                Scene(sentence_id="s3", mode=SceneMode.NONE),
            ]
        )
        assert storyboard.validate_unique_sentences()

        # Invalid: duplicate sentence
        storyboard = Storyboard(
            scenes=[
                Scene(sentence_id="s1", mode=SceneMode.NONE),
                Scene(sentence_id="s2", mode=SceneMode.NONE),
                Scene(sentence_id="s1", mode=SceneMode.NONE),  # Duplicate!
            ]
        )
        assert not storyboard.validate_unique_sentences()

    def test_custom_canvas_size(self):
        """Canvas size can be customized."""
        storyboard = Storyboard(
            canvas_width=720,
            canvas_height=1280
        )

        assert storyboard.canvas_width == 720
        assert storyboard.canvas_height == 1280
