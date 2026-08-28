"""封面配置 schema 测试。"""
import pytest
from pathlib import Path
from pydantic import ValidationError

from app.renders.cover_schemas import (
    CoverType,
    CoverConfig,
    CaptionColor,
    FontFamily,
)


class TestCoverType:
    """封面类型枚举测试。"""

    def test_cover_types(self):
        """验证所有封面类型。"""
        assert CoverType.FIRST_FRAME == "first_frame"
        assert CoverType.MID_FRAME == "mid_frame"
        assert CoverType.VIDEO_PREVIEW == "video_preview"
        assert CoverType.UPLOADED_IMAGE == "uploaded_image"


class TestCoverConfig:
    """封面配置测试。"""

    def test_default_config(self):
        """验证默认配置。"""
        config = CoverConfig()
        assert config.cover_type == CoverType.FIRST_FRAME
        assert config.title is None
        assert config.subtitle is None
        assert config.title_font_size == 72
        assert config.title_color == CaptionColor.white()

    def test_first_frame_cover(self):
        """验证首帧封面配置。"""
        config = CoverConfig(
            cover_type=CoverType.FIRST_FRAME,
            title="测试标题"
        )
        assert config.cover_type == CoverType.FIRST_FRAME
        assert config.title == "测试标题"

    def test_mid_frame_cover(self):
        """验证中点帧封面配置。"""
        config = CoverConfig(
            cover_type=CoverType.MID_FRAME,
            title="测试标题",
            subtitle="副标题"
        )
        assert config.cover_type == CoverType.MID_FRAME
        assert config.subtitle == "副标题"

    def test_video_preview_cover(self):
        """验证视频预览封面配置。"""
        config = CoverConfig(
            cover_type=CoverType.VIDEO_PREVIEW,
            preview_duration_sec=5
        )
        assert config.cover_type == CoverType.VIDEO_PREVIEW
        assert config.preview_duration_sec == 5

    def test_uploaded_image_cover_requires_path(self):
        """M3b: uploaded_image 类型必须提供 source_image_path。"""
        # Without path - should fail validation
        with pytest.raises(ValidationError, match="source_image_path is required"):
            CoverConfig(
                cover_type=CoverType.UPLOADED_IMAGE
            )

        # With path - should succeed
        config = CoverConfig(
            cover_type=CoverType.UPLOADED_IMAGE,
            source_image_path=Path("/path/to/image.jpg")
        )
        assert config.cover_type == CoverType.UPLOADED_IMAGE
        assert config.source_image_path == Path("/path/to/image.jpg")

    def test_uploaded_image_with_title_and_subtitle(self):
        """M3b: uploaded_image 封面可以包含标题和副标题。"""
        config = CoverConfig(
            cover_type=CoverType.UPLOADED_IMAGE,
            source_image_path=Path("/path/to/portrait.png"),
            title="My Title",
            subtitle="My Subtitle"
        )
        assert config.title == "My Title"
        assert config.subtitle == "My Subtitle"

    def test_font_size_range(self):
        """验证字体大小范围 [24, 120]。"""
        # 最小值
        config = CoverConfig(title_font_size=24)
        assert config.title_font_size == 24

        # 最大值
        config = CoverConfig(title_font_size=120)
        assert config.title_font_size == 120

        # 小于最小值
        with pytest.raises(ValidationError, match="greater than or equal to 24"):
            CoverConfig(title_font_size=23)

        # 大于最大值
        with pytest.raises(ValidationError, match="less than or equal to 120"):
            CoverConfig(title_font_size=121)

    def test_preview_duration_range(self):
        """验证预览时长范围 [1, 10] 秒。"""
        # 最小值
        config = CoverConfig(
            cover_type=CoverType.VIDEO_PREVIEW,
            preview_duration_sec=1
        )
        assert config.preview_duration_sec == 1

        # 最大值
        config = CoverConfig(
            cover_type=CoverType.VIDEO_PREVIEW,
            preview_duration_sec=10
        )
        assert config.preview_duration_sec == 10

        # 小于最小值
        with pytest.raises(ValidationError, match="greater than or equal to 1"):
            CoverConfig(
                cover_type=CoverType.VIDEO_PREVIEW,
                preview_duration_sec=0
            )

        # 大于最大值
        with pytest.raises(ValidationError, match="less than or equal to 10"):
            CoverConfig(
                cover_type=CoverType.VIDEO_PREVIEW,
                preview_duration_sec=11
            )

    def test_title_position_normalized(self):
        """验证标题位置使用归一化坐标 [0.0, 1.0]。"""
        config = CoverConfig(
            title="标题",
            title_x=0.5,
            title_y=0.1
        )
        assert config.title_x == 0.5
        assert config.title_y == 0.1

        # 超出范围
        with pytest.raises(ValidationError):
            CoverConfig(title_x=-0.1)

        with pytest.raises(ValidationError):
            CoverConfig(title_x=1.1)

    def test_subtitle_position_normalized(self):
        """验证副标题位置使用归一化坐标 [0.0, 1.0]。"""
        config = CoverConfig(
            subtitle="副标题",
            subtitle_x=0.5,
            subtitle_y=0.2
        )
        assert config.subtitle_x == 0.5
        assert config.subtitle_y == 0.2

    def test_font_family_whitelist(self):
        """验证字体族白名单。"""
        config = CoverConfig(title_font_family=FontFamily.NOTO_SANS_SC)
        assert config.title_font_family == FontFamily.NOTO_SANS_SC

        config = CoverConfig(title_font_family=FontFamily.ARIAL)
        assert config.title_font_family == FontFamily.ARIAL

    def test_color_configuration(self):
        """验证颜色配置。"""
        # 白色标题
        config = CoverConfig(
            title="标题",
            title_color=CaptionColor.white()
        )
        assert config.title_color.r == 255
        assert config.title_color.g == 255
        assert config.title_color.b == 255

        # 黑色副标题
        config = CoverConfig(
            subtitle="副标题",
            subtitle_color=CaptionColor.black()
        )
        assert config.subtitle_color.r == 0
        assert config.subtitle_color.g == 0
        assert config.subtitle_color.b == 0

    def test_stroke_configuration(self):
        """验证描边配置。"""
        config = CoverConfig(
            title="标题",
            title_stroke_width=3,
            title_stroke_color=CaptionColor.black()
        )
        assert config.title_stroke_width == 3
        assert config.title_stroke_color.r == 0

        # 描边宽度范围 [0, 10]
        with pytest.raises(ValidationError):
            CoverConfig(title_stroke_width=-1)

        with pytest.raises(ValidationError):
            CoverConfig(title_stroke_width=11)

    def test_m3b_title_background_configuration(self):
        """M3b: 验证标题背景配置。"""
        config = CoverConfig(
            title="标题",
            title_background_enabled=True,
            title_background_color=CaptionColor(r=50, g=60, b=70, a=0.7),
            title_background_padding=12
        )
        assert config.title_background_enabled is True
        assert config.title_background_color.r == 50
        assert config.title_background_color.g == 60
        assert config.title_background_color.b == 70
        assert config.title_background_color.a == 0.7
        assert config.title_background_padding == 12

    def test_m3b_subtitle_background_configuration(self):
        """M3b: 验证副标题背景配置。"""
        config = CoverConfig(
            subtitle="副标题",
            subtitle_background_enabled=True,
            subtitle_background_color=CaptionColor(r=10, g=20, b=30, a=0.5),
            subtitle_background_padding=8
        )
        assert config.subtitle_background_enabled is True
        assert config.subtitle_background_color.r == 10
        assert config.subtitle_background_padding == 8

    def test_m3b_title_horizontal_alignment(self):
        """M3b: 验证标题水平对齐配置。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            title="标题",
            title_horizontal_align=HorizontalAlign.LEFT
        )
        assert config.title_horizontal_align == HorizontalAlign.LEFT

        config = CoverConfig(
            title="标题",
            title_horizontal_align=HorizontalAlign.CENTER
        )
        assert config.title_horizontal_align == HorizontalAlign.CENTER

        config = CoverConfig(
            title="标题",
            title_horizontal_align=HorizontalAlign.RIGHT
        )
        assert config.title_horizontal_align == HorizontalAlign.RIGHT

    def test_m3b_subtitle_horizontal_alignment(self):
        """M3b: 验证副标题水平对齐配置。"""
        from app.renders.caption_schemas import HorizontalAlign

        config = CoverConfig(
            subtitle="副标题",
            subtitle_horizontal_align=HorizontalAlign.RIGHT
        )
        assert config.subtitle_horizontal_align == HorizontalAlign.RIGHT

    def test_m3b_background_padding_range(self):
        """M3b: 验证背景 padding 范围 [0, 50]。"""
        config = CoverConfig(title="Test", title_background_padding=0)
        assert config.title_background_padding == 0

        config = CoverConfig(title="Test", title_background_padding=50)
        assert config.title_background_padding == 50

        with pytest.raises(ValidationError):
            CoverConfig(title="Test", title_background_padding=-1)

        with pytest.raises(ValidationError):
            CoverConfig(title="Test", title_background_padding=51)
