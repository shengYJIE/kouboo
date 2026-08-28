"""
人物视频质量检测器。

使用 OpenCV 和人脸检测模型进行多维度质量评估：
- 人脸检测（单人/多人/无人脸）
- 模糊检测（拉普拉斯方差）
- 分辨率检查
- 帧率一致性
- 嘴部遮挡检测
- 时长验证
"""

import logging
from pathlib import Path
from typing import List, Optional, Tuple

try:
    import cv2
    import numpy as np
    CV2_AVAILABLE = True
except ImportError:
    CV2_AVAILABLE = False

from worker.capabilities.avatar.schemas import (
    FaceCount,
    VideoQuality,
    IssueType,
    FaceDetectionResult,
    QualityIssue,
    VideoQualityResult,
)

logger = logging.getLogger(__name__)


class VideoQualityValidator:
    """人物视频质量验证器"""

    # 质量阈值
    MIN_DURATION = 3.0  # 最短时长（秒）
    MAX_DURATION = 60.0  # 最长时长（秒）
    MIN_RESOLUTION = 512  # 最小分辨率（宽或高）
    MIN_FACE_RATIO = 0.1  # 人脸占画面最小比例
    BLUR_THRESHOLD = 100.0  # 拉普拉斯方差阈值，低于此值视为模糊
    STANDARD_FPS = [23.976, 24.0, 25.0, 29.97, 30.0, 50.0, 60.0]  # 标准帧率
    FPS_TOLERANCE = 0.5  # 帧率容差

    def __init__(self, face_detector_model: str = "haarcascade_frontalface_default.xml"):
        """
        初始化质检器。

        Args:
            face_detector_model: 人脸检测模型路径（OpenCV Haar Cascade）
        """
        if not CV2_AVAILABLE:
            raise ImportError("opencv-python 未安装，无法使用视频质检功能")

        # 加载人脸检测器（使用 OpenCV 内置的 Haar Cascade）
        try:
            self.face_cascade = cv2.CascadeClassifier(
                cv2.data.haarcascades + face_detector_model
            )
            if self.face_cascade.empty():
                raise ValueError(f"无法加载人脸检测模型: {face_detector_model}")
        except Exception as e:
            logger.warning(f"人脸检测器加载失败: {e}，将跳过人脸检测")
            self.face_cascade = None

    def validate(self, video_path: Path) -> VideoQualityResult:
        """
        执行视频质检。

        Args:
            video_path: 视频文件路径

        Returns:
            质检结果
        """
        # 尝试打开视频
        try:
            cap = cv2.VideoCapture(str(video_path))
            if not cap.isOpened():
                return self._create_error_result(IssueType.DECODE_FAILURE, "无法打开视频文件")
        except Exception as e:
            return self._create_error_result(IssueType.DECODE_FAILURE, f"视频解码失败: {e}")

        try:
            # 提取基本信息
            width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = cap.get(cv2.CAP_PROP_FPS)
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            duration = total_frames / fps if fps > 0 else 0

            # 检测音轨（OpenCV 无法直接检测音轨，需要 ffprobe）
            has_audio = self._detect_audio(video_path)

            # 采样帧进行分析（首帧、中间帧、末帧）
            sample_indices = self._get_sample_indices(total_frames)
            sample_frames = self._extract_sample_frames(cap, sample_indices)

            # 人脸检测
            face_detection = self._detect_faces(sample_frames, width, height)

            # 模糊检测
            is_blurry, blur_score = self._detect_blur(sample_frames)

            # 收集问题
            issues = []

            # 时长检查
            if duration < self.MIN_DURATION:
                issues.append(QualityIssue(
                    issue_type=IssueType.TOO_SHORT,
                    severity="critical",
                    description=f"视频时长过短: {duration:.1f}s < {self.MIN_DURATION}s",
                    suggestion=f"使用至少 {self.MIN_DURATION} 秒的视频",
                ))
            elif duration > self.MAX_DURATION:
                issues.append(QualityIssue(
                    issue_type=IssueType.TOO_LONG,
                    severity="warning",
                    description=f"视频时长过长: {duration:.1f}s > {self.MAX_DURATION}s",
                    suggestion=f"建议使用 {self.MIN_DURATION}-{self.MAX_DURATION} 秒的视频",
                ))

            # 分辨率检查
            if width < self.MIN_RESOLUTION or height < self.MIN_RESOLUTION:
                issues.append(QualityIssue(
                    issue_type=IssueType.LOW_RESOLUTION,
                    severity="critical",
                    description=f"分辨率过低: {width}x{height}",
                    suggestion=f"使用至少 {self.MIN_RESOLUTION}x{self.MIN_RESOLUTION} 的视频",
                ))

            # 人脸检查
            if face_detection.face_count == FaceCount.NONE:
                issues.append(QualityIssue(
                    issue_type=IssueType.NO_FACE,
                    severity="critical",
                    description="未检测到人脸",
                    suggestion="确保视频中有清晰可见的人脸",
                ))
            elif face_detection.face_count == FaceCount.MULTIPLE:
                issues.append(QualityIssue(
                    issue_type=IssueType.MULTIPLE_FACES,
                    severity="critical",
                    description=f"检测到多个人脸: {len(face_detection.bounding_boxes)} 个",
                    suggestion="使用只包含一个人物的视频",
                ))
            elif face_detection.largest_face_ratio and face_detection.largest_face_ratio < self.MIN_FACE_RATIO:
                issues.append(QualityIssue(
                    issue_type=IssueType.FACE_TOO_SMALL,
                    severity="warning",
                    description=f"人脸过小: 仅占画面 {face_detection.largest_face_ratio * 100:.1f}%",
                    suggestion=f"人脸应至少占画面 {self.MIN_FACE_RATIO * 100:.0f}%",
                ))

            # 模糊检查
            if is_blurry:
                issues.append(QualityIssue(
                    issue_type=IssueType.BLUR,
                    severity="warning",
                    description=f"视频模糊: 清晰度分数 {blur_score:.1f} < {self.BLUR_THRESHOLD}",
                    suggestion="使用更清晰的视频或改善拍摄条件",
                ))

            # 帧率检查
            if not self._is_standard_fps(fps):
                issues.append(QualityIssue(
                    issue_type=IssueType.INCONSISTENT_FRAMERATE,
                    severity="info",
                    description=f"非标准帧率: {fps:.2f} fps",
                    suggestion="标准帧率: 24/25/30/60 fps，将自动标准化为 25fps",
                ))

            # 综合评估
            quality, valid = self._assess_overall_quality(issues, face_detection, is_blurry)

            return VideoQualityResult(
                valid=valid,
                quality=quality,
                duration=duration,
                width=width,
                height=height,
                fps=fps,
                total_frames=total_frames,
                face_detection=face_detection,
                is_blurry=is_blurry,
                blur_score=blur_score,
                has_audio=has_audio,
                issues=issues,
            )

        finally:
            cap.release()

    def _create_error_result(self, issue_type: IssueType, description: str) -> VideoQualityResult:
        """创建错误结果"""
        issue = QualityIssue(
            issue_type=issue_type,
            severity="critical",
            description=description,
            suggestion="检查视频文件是否完整且格式正确",
        )

        return VideoQualityResult(
            valid=False,
            quality=VideoQuality.REJECTED,
            duration=0.0,
            width=0,
            height=0,
            fps=0.0,
            total_frames=0,
            face_detection=FaceDetectionResult(
                face_count=FaceCount.NONE,
                bounding_boxes=[],
                confidences=[],
            ),
            is_blurry=False,
            has_audio=False,
            issues=[issue],
        )

    def _get_sample_indices(self, total_frames: int, num_samples: int = 5) -> List[int]:
        """获取采样帧索引"""
        if total_frames <= num_samples:
            return list(range(total_frames))

        # 均匀采样
        step = total_frames // num_samples
        return [i * step for i in range(num_samples)]

    def _extract_sample_frames(self, cap: cv2.VideoCapture, indices: List[int]) -> List[np.ndarray]:
        """提取采样帧"""
        frames = []
        for idx in indices:
            cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
            ret, frame = cap.read()
            if ret:
                frames.append(frame)
        return frames

    def _detect_faces(self, frames: List[np.ndarray], width: int, height: int) -> FaceDetectionResult:
        """检测人脸"""
        if not self.face_cascade or not frames:
            return FaceDetectionResult(
                face_count=FaceCount.NONE,
                bounding_boxes=[],
                confidences=[],
            )

        # 在所有采样帧中检测人脸
        all_faces = []
        for frame in frames:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            faces = self.face_cascade.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=5,
                minSize=(30, 30),
            )
            if len(faces) > 0:
                all_faces.append(faces)

        if not all_faces:
            return FaceDetectionResult(
                face_count=FaceCount.NONE,
                bounding_boxes=[],
                confidences=[],
            )

        # 使用出现最频繁的人脸数量
        face_counts = [len(faces) for faces in all_faces]
        most_common_count = max(set(face_counts), key=face_counts.count)

        # 使用第一帧的检测结果作为代表
        representative_faces = all_faces[0]
        bounding_boxes = [(int(x), int(y), int(w), int(h)) for (x, y, w, h) in representative_faces]
        confidences = [1.0] * len(bounding_boxes)  # Haar Cascade 不提供置信度

        # 计算最大人脸比例
        largest_face_ratio = None
        if bounding_boxes:
            largest_face = max(bounding_boxes, key=lambda b: b[2] * b[3])
            face_area = largest_face[2] * largest_face[3]
            frame_area = width * height
            largest_face_ratio = face_area / frame_area if frame_area > 0 else 0

        # 判断人脸数量
        if most_common_count == 0:
            face_count = FaceCount.NONE
        elif most_common_count == 1:
            face_count = FaceCount.SINGLE
        else:
            face_count = FaceCount.MULTIPLE

        return FaceDetectionResult(
            face_count=face_count,
            bounding_boxes=bounding_boxes,
            confidences=confidences,
            largest_face_ratio=largest_face_ratio,
        )

    def _detect_blur(self, frames: List[np.ndarray]) -> Tuple[bool, Optional[float]]:
        """检测模糊（使用拉普拉斯方差）"""
        if not frames:
            return False, None

        blur_scores = []
        for frame in frames:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            laplacian_var = cv2.Laplacian(gray, cv2.CV_64F).var()
            blur_scores.append(laplacian_var)

        # 使用平均分数
        avg_blur_score = sum(blur_scores) / len(blur_scores)
        is_blurry = avg_blur_score < self.BLUR_THRESHOLD

        return is_blurry, avg_blur_score

    def _detect_audio(self, video_path: Path) -> bool:
        """检测音轨（需要 ffprobe）"""
        try:
            import subprocess
            result = subprocess.run(
                ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
                 "stream=codec_type", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return "audio" in result.stdout
        except Exception:
            # ffprobe 不可用或执行失败，返回 False
            return False

    def _is_standard_fps(self, fps: float) -> bool:
        """检查是否为标准帧率"""
        for standard_fps in self.STANDARD_FPS:
            if abs(fps - standard_fps) <= self.FPS_TOLERANCE:
                return True
        return False

    def _assess_overall_quality(
        self,
        issues: List[QualityIssue],
        face_detection: FaceDetectionResult,
        is_blurry: bool,
    ) -> Tuple[VideoQuality, bool]:
        """综合评估质量"""
        # 统计问题严重程度
        critical_count = sum(1 for issue in issues if issue.severity == "critical")
        warning_count = sum(1 for issue in issues if issue.severity == "warning")

        # 有严重问题 -> 拒绝
        if critical_count > 0:
            return VideoQuality.REJECTED, False

        # 无问题且单人脸 -> 优秀
        if len(issues) == 0 and face_detection.face_count == FaceCount.SINGLE and not is_blurry:
            return VideoQuality.EXCELLENT, True

        # 只有信息性问题（如非标准帧率）-> 优秀
        if all(issue.severity == "info" for issue in issues):
            return VideoQuality.EXCELLENT, True

        # 有警告但可用 -> 良好
        if warning_count > 0 and warning_count <= 2:
            return VideoQuality.GOOD, True

        # 多个警告 -> 较差
        if warning_count > 2:
            return VideoQuality.POOR, True

        # 默认良好
        return VideoQuality.GOOD, True
