"""封面生成模块。

使用 FFmpeg 从渲染完成的视频中提取封面：
1. 静态图封面：提取指定时间点的单帧
2. 动态视频封面：提取前 N 秒作为预览

支持标题和副标题叠加（归一化坐标）。
"""
import logging
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# 导入后端 schema（跨项目依赖）
backend_path = Path(__file__).resolve().parents[3] / "backend"
sys.path.insert(0, str(backend_path))

from app.renders.cover_schemas import CoverType, CoverConfig, FontFamily, HorizontalAlign  # noqa: E402
from worker.media.font_registry import BUNDLED_FONT_FAMILIES, font_file_for  # noqa: E402


# 字体回退映射（与 captions.py 一致）
FONT_FALLBACK_MAP = {
    FontFamily.NOTO_SANS_SC: ["NotoSansSC-Regular.ttf", "NotoSansCJKsc-Regular.ttf", "Arial.ttf"],
    FontFamily.ARIAL: ["Arial.ttf", "arial.ttf"],
    FontFamily.HELVETICA: ["Helvetica.ttf", "Arial.ttf"],
    FontFamily.PINGFANG_SC: ["PingFang.ttc", "PingFangSC-Regular.ttf", "Arial.ttf"],
    FontFamily.MICROSOFT_YAHEI: ["msyh.ttc", "msyh.ttf", "Arial.ttf"],
    FontFamily.NOTO_SERIF_SC: ["NotoSerifSC-Regular.ttf", "NotoSerifCJKsc-Regular.ttf", "TimesNewRoman.ttf"],
    FontFamily.TIMES_NEW_ROMAN: ["times.ttf", "TimesNewRoman.ttf"],
    FontFamily.COURIER_NEW: ["cour.ttf", "CourierNew.ttf"],
    FontFamily.SOURCE_CODE_PRO: ["SourceCodePro-Regular.ttf", "CourierNew.ttf"],
}


def _escape_drawtext(text: str) -> str:
    """Escape text for FFmpeg drawtext filter.

    Args:
        text: Raw text that may contain special characters

    Returns:
        Escaped text safe for drawtext filter
    """
    # Escape backslash first (order matters)
    escaped = text.replace('\\', '\\\\')
    # Escape FFmpeg filter metacharacters
    escaped = escaped.replace("'", "\\'")
    escaped = escaped.replace(":", "\\:")
    escaped = escaped.replace(",", "\\,")
    escaped = escaped.replace(";", "\\;")
    escaped = escaped.replace("%", "\\%")
    escaped = escaped.replace("[", "\\[")
    escaped = escaped.replace("]", "\\]")
    escaped = escaped.replace("\r\n", "\n")
    escaped = escaped.replace("\r", "\n")
    return escaped


def _wrap_cover_title(
    text: str,
    *,
    font_size: int,
    max_width_px: int,
) -> str:
    compact = " ".join(text.split())
    if not compact:
        raise ValueError("cover title cannot be blank")

    def width(value: str) -> float:
        return sum(
            font_size
            * (
                0
                if unicodedata.combining(char)
                else 1
                if unicodedata.east_asian_width(char) in {"F", "W"}
                else 0.33
                if char.isspace()
                else 0.6
            )
            for char in value
        )

    lines: list[str] = []
    current = ""
    for char in compact:
        if width(current + char) <= max_width_px:
            current += char
            continue
        if not current:
            raise ValueError("cover title cannot fit within two lines")
        if len(lines) == 1:
            current = current.rstrip()
            while current and width(current + "…") > max_width_px:
                current = current[:-1].rstrip()
            if width("…") > max_width_px:
                raise ValueError("cover title cannot fit within two lines")
            return f"{lines[0]}\n{current}…"
        lines.append(current.rstrip())
        current = char.lstrip()
    if current:
        lines.append(current.rstrip())
    if len(lines) > 2:
        raise ValueError("cover title cannot fit within two lines")
    return "\n".join(lines)


def _get_font_with_fallback(font_family: FontFamily) -> str:
    """获取字体文件路径，支持回退链。

    Args:
        font_family: 字体族

    Returns:
        第一个找到的字体文件路径

    Raises:
        FileNotFoundError: 所有回退字体都不存在
    """
    family_name = getattr(font_family, "value", font_family)
    if family_name in BUNDLED_FONT_FAMILIES:
        return str(font_file_for(str(family_name)))

    fallback_chain = FONT_FALLBACK_MAP.get(font_family, ["Arial.ttf"])

    # 常见字体搜索路径
    font_search_paths = [
        Path("/usr/share/fonts"),
        Path("/System/Library/Fonts"),
        Path("C:/Windows/Fonts"),
        Path.home() / ".fonts",
    ]

    for font_name in fallback_chain:
        for search_path in font_search_paths:
            if not search_path.exists():
                continue

            # 递归搜索字体文件
            for font_path in search_path.rglob(font_name):
                if font_path.is_file():
                    logger.debug(f"Font found: {font_family} -> {font_path}")
                    return str(font_path)

    # 所有回退都失败，返回字体名称（让 FFmpeg 使用系统默认）
    logger.warning(f"No font file found for {font_family}, using font name fallback")
    return fallback_chain[0].replace(".ttf", "").replace(".ttc", "").replace(".otf", "")


def build_cover_filter(config: CoverConfig, video_width: int, video_height: int) -> str:
    """构建封面标题叠加的 FFmpeg 过滤器。

    Args:
        config: 封面配置
        video_width: 视频宽度（像素）
        video_height: 视频高度（像素）

    Returns:
        FFmpeg drawtext 过滤器字符串，无标题时返回空字符串
    """
    filters = []

    # 标题过滤器
    if config.title:
        title_y_px = int(config.title_y * video_height)
        title_font = _escape_drawtext(
            _get_font_with_fallback(config.title_font_family)
        )

        # 转义文本中的特殊字符
        display_title = _wrap_cover_title(
            config.title,
            font_size=config.title_font_size,
            max_width_px=round(video_width * 0.9),
        )
        escaped_title = _escape_drawtext(display_title)

        # 计算 x 位置（根据对齐方式）
        title_x_anchor = int(config.title_x * video_width)
        if config.title_horizontal_align == HorizontalAlign.LEFT:
            title_x_expr = str(title_x_anchor)
        elif config.title_horizontal_align == HorizontalAlign.CENTER:
            title_x_expr = f"{title_x_anchor}-text_w/2"
        else:  # RIGHT
            title_x_expr = f"{title_x_anchor}-text_w"

        title_filter = (
            f"drawtext=text='{escaped_title}':"
            f"fontfile={title_font}:"
            f"fontsize={config.title_font_size}:"
            f"fontcolor=0x{config.title_color.r:02X}{config.title_color.g:02X}{config.title_color.b:02X}:"
            f"x={title_x_expr}:"
            f"y={title_y_px}:"
            f"borderw={config.title_stroke_width}:"
            f"bordercolor=0x{config.title_stroke_color.r:02X}{config.title_stroke_color.g:02X}{config.title_stroke_color.b:02X}"
        )

        # 添加背景
        if config.title_background_enabled:
            boxcolor = (
                f"0x{config.title_background_color.r:02X}"
                f"{config.title_background_color.g:02X}"
                f"{config.title_background_color.b:02X}"
                f"@{config.title_background_color.a:g}"
            )
            title_filter += f":box=1:boxcolor={boxcolor}:boxborderw={config.title_background_padding}"

        filters.append(title_filter)

    # 副标题过滤器
    if config.subtitle:
        subtitle_y_px = int(config.subtitle_y * video_height)
        subtitle_font = _escape_drawtext(
            _get_font_with_fallback(config.subtitle_font_family)
        )

        escaped_subtitle = _escape_drawtext(config.subtitle)

        # 计算 x 位置（根据对齐方式）
        subtitle_x_anchor = int(config.subtitle_x * video_width)
        if config.subtitle_horizontal_align == HorizontalAlign.LEFT:
            subtitle_x_expr = str(subtitle_x_anchor)
        elif config.subtitle_horizontal_align == HorizontalAlign.CENTER:
            subtitle_x_expr = f"{subtitle_x_anchor}-text_w/2"
        else:  # RIGHT
            subtitle_x_expr = f"{subtitle_x_anchor}-text_w"

        subtitle_filter = (
            f"drawtext=text='{escaped_subtitle}':"
            f"fontfile={subtitle_font}:"
            f"fontsize={config.subtitle_font_size}:"
            f"fontcolor=0x{config.subtitle_color.r:02X}{config.subtitle_color.g:02X}{config.subtitle_color.b:02X}:"
            f"x={subtitle_x_expr}:"
            f"y={subtitle_y_px}:"
            f"borderw={config.subtitle_stroke_width}:"
            f"bordercolor=0x{config.subtitle_stroke_color.r:02X}{config.subtitle_stroke_color.g:02X}{config.subtitle_stroke_color.b:02X}"
        )

        # 添加背景
        if config.subtitle_background_enabled:
            boxcolor = (
                f"0x{config.subtitle_background_color.r:02X}"
                f"{config.subtitle_background_color.g:02X}"
                f"{config.subtitle_background_color.b:02X}"
                f"@{config.subtitle_background_color.a:g}"
            )
            subtitle_filter += f":box=1:boxcolor={boxcolor}:boxborderw={config.subtitle_background_padding}"

        filters.append(subtitle_filter)

    return ",".join(filters)


def _get_frame_timestamp(cover_type: CoverType, first_sentence_duration_ms: int) -> Optional[str]:
    """计算提取帧的时间戳。

    Args:
        cover_type: 封面类型
        first_sentence_duration_ms: 首句时长（毫秒）

    Returns:
        时间戳字符串（HH:MM:SS.mmm），video_preview 返回 None
    """
    if cover_type == CoverType.FIRST_FRAME:
        return "00:00:00.000"

    elif cover_type == CoverType.MID_FRAME:
        # 首句中点
        mid_ms = first_sentence_duration_ms // 2
        hours = mid_ms // 3600000
        minutes = (mid_ms % 3600000) // 60000
        seconds = (mid_ms % 60000) // 1000
        milliseconds = mid_ms % 1000
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{milliseconds:03d}"

    elif cover_type == CoverType.VIDEO_PREVIEW:
        # 视频预览不需要时间戳
        return None

    else:
        raise ValueError(f"Unknown cover type: {cover_type}")


def generate_cover(
    video_path: Optional[str],
    output_path: str,
    config: CoverConfig,
    first_sentence_duration_ms: int,
    video_width: int = 1080,
    video_height: int = 1920
) -> str:
    """生成视频封面。

    Args:
        video_path: 输入视频路径（uploaded_image 模式可为 None）
        output_path: 输出封面路径（.jpg 或 .mp4）
        config: 封面配置
        first_sentence_duration_ms: 首句时长（用于计算中点帧）
        video_width: 视频宽度（默认 1080）
        video_height: 视频高度（默认 1920）

    Returns:
        生成的封面文件路径

    Raises:
        FileNotFoundError: 输入视频或图片不存在
        subprocess.CalledProcessError: FFmpeg 执行失败
    """
    # Validate input source exists
    if config.cover_type == CoverType.UPLOADED_IMAGE:
        # Use uploaded image as source
        if config.source_image_path is None:
            raise ValueError("source_image_path is required for uploaded_image cover type")

        source_path = Path(config.source_image_path)
        if not source_path.exists():
            raise FileNotFoundError(f"Source image not found: {source_path}")
        if not source_path.is_file():
            raise FileNotFoundError(f"Source image path is not a file: {source_path}")

        input_path = str(source_path)
    else:
        # Use video as source
        if video_path is None:
            raise ValueError("video_path is required for generated covers")
        video_path_obj = Path(video_path)
        if not video_path_obj.exists():
            raise FileNotFoundError(f"Video file not found: {video_path}")
        input_path = str(video_path_obj)

    output_path_obj = Path(output_path)
    output_path_obj.parent.mkdir(parents=True, exist_ok=True)

    # 构建标题叠加过滤器
    title_filter = build_cover_filter(config, video_width, video_height)

    if config.cover_type == CoverType.UPLOADED_IMAGE:
        # 静态图封面：从上传图片生成，缩放并填充到 1080x1920
        # Use scale and pad to fit the image into the canvas
        scale_pad_filter = f"scale={video_width}:{video_height}:force_original_aspect_ratio=decrease,pad={video_width}:{video_height}:(ow-iw)/2:(oh-ih)/2:black"

        if title_filter:
            vf_filter = f"{scale_pad_filter},{title_filter}"
        else:
            vf_filter = scale_pad_filter

        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-vf", vf_filter,
            "-frames:v", "1",
            str(output_path)
        ]

    elif config.cover_type == CoverType.VIDEO_PREVIEW:
        # 动态视频封面：提取前 N 秒
        cmd = [
            "ffmpeg", "-y",
            "-i", input_path,
            "-t", str(config.preview_duration_sec),
            "-c:v", "libx264",
            "-c:a", "aac",
        ]

        if title_filter:
            cmd.extend(["-vf", title_filter])

        cmd.append(str(output_path))

    else:
        # 静态图封面：提取单帧
        timestamp = _get_frame_timestamp(config.cover_type, first_sentence_duration_ms)
        if timestamp is None:
            raise ValueError("cover type does not provide a frame timestamp")

        cmd = [
            "ffmpeg", "-y",
            "-ss", timestamp,
            "-i", input_path,
            "-frames:v", "1",
        ]

        if title_filter:
            cmd.extend(["-vf", title_filter])

        cmd.append(str(output_path))

    logger.info(f"Generating cover: {config.cover_type}, output: {output_path}")
    logger.debug(f"FFmpeg command: {' '.join(cmd)}")

    result = subprocess.run(cmd, capture_output=True, text=True, check=True)

    if result.returncode != 0:
        logger.error(f"FFmpeg stderr: {result.stderr}")
        raise subprocess.CalledProcessError(result.returncode, cmd, result.stdout, result.stderr)

    logger.info(f"Cover generated: {output_path}")
    return str(output_path)
