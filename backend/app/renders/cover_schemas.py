"""封面配置 schema。

支持四种封面类型：
1. first_frame - 静态图，提取视频第一帧
2. mid_frame - 静态图，提取首句中点帧
3. video_preview - 动态视频，提取前 N 秒预览
4. uploaded_image - 使用用户上传的图片

标题和副标题支持自定义字体、颜色、位置（归一化坐标）。
"""
from enum import Enum
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field, model_validator

from app.renders.caption_schemas import CaptionColor, FontFamily, HorizontalAlign


class CoverType(str, Enum):
    """封面类型。"""
    FIRST_FRAME = "first_frame"  # 静态图：第一帧
    MID_FRAME = "mid_frame"  # 静态图：首句中点帧
    VIDEO_PREVIEW = "video_preview"  # 动态视频：前 N 秒预览
    UPLOADED_IMAGE = "uploaded_image"  # 静态图：用户上传的图片


class CoverConfig(BaseModel):
    """封面配置。"""

    # 封面类型
    cover_type: CoverType = Field(default=CoverType.FIRST_FRAME)

    # 视频预览时长（仅 video_preview 类型使用）
    preview_duration_sec: int = Field(ge=1, le=10, default=3, description="预览时长（秒）")

    # 上传图片路径（仅 uploaded_image 类型使用）
    source_image_path: Optional[Path] = Field(default=None, description="上传图片的路径")

    @model_validator(mode="after")
    def require_uploaded_image_path(self) -> "CoverConfig":
        if self.cover_type == CoverType.UPLOADED_IMAGE and self.source_image_path is None:
            raise ValueError("source_image_path is required for uploaded_image cover type")
        return self

    # 标题配置
    title: Optional[str] = Field(default=None, description="标题文字")
    title_font_family: FontFamily = Field(default=FontFamily.NOTO_SANS_SC)
    title_font_size: int = Field(ge=24, le=120, default=72)
    title_color: CaptionColor = Field(default_factory=CaptionColor.white)
    title_x: float = Field(ge=0.0, le=1.0, default=0.5, description="标题 x 坐标（归一化）")
    title_y: float = Field(ge=0.0, le=1.0, default=0.1, description="标题 y 坐标（归一化）")
    title_stroke_width: int = Field(ge=0, le=10, default=2, description="标题描边宽度")
    title_stroke_color: CaptionColor = Field(default_factory=CaptionColor.black)
    title_horizontal_align: HorizontalAlign = Field(default=HorizontalAlign.CENTER, description="标题水平对齐")
    title_background_enabled: bool = Field(default=False, description="标题背景框是否启用")
    title_background_color: CaptionColor = Field(
        default_factory=lambda: CaptionColor(r=0, g=0, b=0, a=0.6),
        description="标题背景框颜色"
    )
    title_background_padding: int = Field(ge=0, le=50, default=10, description="标题背景框内边距（像素）")

    # 副标题配置
    subtitle: Optional[str] = Field(default=None, description="副标题文字")
    subtitle_font_family: FontFamily = Field(default=FontFamily.NOTO_SANS_SC)
    subtitle_font_size: int = Field(ge=24, le=120, default=48)
    subtitle_color: CaptionColor = Field(default_factory=CaptionColor.white)
    subtitle_x: float = Field(ge=0.0, le=1.0, default=0.5, description="副标题 x 坐标（归一化）")
    subtitle_y: float = Field(ge=0.0, le=1.0, default=0.2, description="副标题 y 坐标（归一化）")
    subtitle_stroke_width: int = Field(ge=0, le=10, default=2, description="副标题描边宽度")
    subtitle_stroke_color: CaptionColor = Field(default_factory=CaptionColor.black)
    subtitle_horizontal_align: HorizontalAlign = Field(default=HorizontalAlign.CENTER, description="副标题水平对齐")
    subtitle_background_enabled: bool = Field(default=False, description="副标题背景框是否启用")
    subtitle_background_color: CaptionColor = Field(
        default_factory=lambda: CaptionColor(r=0, g=0, b=0, a=0.6),
        description="副标题背景框颜色"
    )
    subtitle_background_padding: int = Field(ge=0, le=50, default=10, description="副标题背景框内边距（像素）")

    model_config = {"use_enum_values": True}
