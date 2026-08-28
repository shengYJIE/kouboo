"""
人物库管理测试。

测试策略：
1. 添加/获取/删除人物
2. 质量过滤
3. 缓存键生成
4. 元数据管理
"""

import pytest
from pathlib import Path
from datetime import datetime

from worker.capabilities.avatar.schemas import (
    AvatarMetadata,
    AvatarLibrary,
    VideoQuality,
    VideoQualityResult,
    FaceDetectionResult,
    FaceCount,
)


class TestAvatarLibrary:
    """人物库测试"""

    def test_add_avatar(self, tmp_path):
        """测试添加人物"""
        library = AvatarLibrary()
        avatar = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试描述",
            original_video_path=tmp_path / "test.mp4",
            created_at=datetime.utcnow().isoformat() + "Z",
        )

        library.add_avatar(avatar)
        assert len(library.avatars) == 1
        assert library.get_avatar("avatar1") == avatar

    def test_get_avatar(self, tmp_path):
        """测试获取人物"""
        library = AvatarLibrary()
        avatar = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试描述",
            original_video_path=tmp_path / "test.mp4",
        )
        library.add_avatar(avatar)

        retrieved = library.get_avatar("avatar1")
        assert retrieved is not None
        assert retrieved.avatar_id == "avatar1"
        assert retrieved.name == "测试人物"

    def test_get_nonexistent_avatar(self):
        """测试获取不存在的人物"""
        library = AvatarLibrary()
        retrieved = library.get_avatar("nonexistent")
        assert retrieved is None

    def test_remove_avatar(self, tmp_path):
        """测试移除人物"""
        library = AvatarLibrary()
        avatar = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试描述",
            original_video_path=tmp_path / "test.mp4",
        )
        library.add_avatar(avatar)

        success = library.remove_avatar("avatar1")
        assert success
        assert len(library.avatars) == 0
        assert library.get_avatar("avatar1") is None

    def test_remove_nonexistent_avatar(self):
        """测试移除不存在的人物"""
        library = AvatarLibrary()
        success = library.remove_avatar("nonexistent")
        assert not success

    def test_update_avatar(self, tmp_path):
        """测试更新人物（通过重新添加）"""
        library = AvatarLibrary()
        avatar1 = AvatarMetadata(
            avatar_id="avatar1",
            name="原始名称",
            description="原始描述",
            original_video_path=tmp_path / "test.mp4",
        )
        library.add_avatar(avatar1)

        avatar2 = AvatarMetadata(
            avatar_id="avatar1",
            name="更新名称",
            description="更新描述",
            original_video_path=tmp_path / "test.mp4",
        )
        library.add_avatar(avatar2)

        assert len(library.avatars) == 1
        retrieved = library.get_avatar("avatar1")
        assert retrieved.name == "更新名称"
        assert retrieved.description == "更新描述"

    def test_list_all_avatars(self, tmp_path):
        """测试列出所有人物"""
        library = AvatarLibrary()

        for i in range(3):
            avatar = AvatarMetadata(
                avatar_id=f"avatar{i}",
                name=f"人物{i}",
                description=f"描述{i}",
                original_video_path=tmp_path / f"test{i}.mp4",
            )
            library.add_avatar(avatar)

        avatars = library.list_avatars()
        assert len(avatars) == 3

    def test_list_avatars_by_quality(self, tmp_path):
        """测试按质量过滤人物"""
        library = AvatarLibrary()

        # 添加优秀质量人物
        avatar1 = AvatarMetadata(
            avatar_id="avatar1",
            name="优秀人物",
            description="优秀",
            original_video_path=tmp_path / "test1.mp4",
            quality_result=VideoQualityResult(
                valid=True,
                quality=VideoQuality.EXCELLENT,
                duration=10.0,
                width=1920,
                height=1080,
                fps=25.0,
                total_frames=250,
                face_detection=FaceDetectionResult(
                    face_count=FaceCount.SINGLE,
                    bounding_boxes=[(100, 100, 200, 200)],
                    confidences=[0.95],
                ),
                is_blurry=False,
            ),
        )
        library.add_avatar(avatar1)

        # 添加良好质量人物
        avatar2 = AvatarMetadata(
            avatar_id="avatar2",
            name="良好人物",
            description="良好",
            original_video_path=tmp_path / "test2.mp4",
            quality_result=VideoQualityResult(
                valid=True,
                quality=VideoQuality.GOOD,
                duration=10.0,
                width=1920,
                height=1080,
                fps=25.0,
                total_frames=250,
                face_detection=FaceDetectionResult(
                    face_count=FaceCount.SINGLE,
                    bounding_boxes=[(100, 100, 200, 200)],
                    confidences=[0.95],
                ),
                is_blurry=False,
            ),
        )
        library.add_avatar(avatar2)

        # 过滤优秀质量
        excellent_avatars = library.list_avatars(quality_filter=VideoQuality.EXCELLENT)
        assert len(excellent_avatars) == 1
        assert excellent_avatars[0].avatar_id == "avatar1"

        # 过滤良好质量
        good_avatars = library.list_avatars(quality_filter=VideoQuality.GOOD)
        assert len(good_avatars) == 1
        assert good_avatars[0].avatar_id == "avatar2"


class TestCacheKey:
    """缓存键测试"""

    def test_cache_key_generation(self, tmp_path):
        """测试缓存键生成"""
        video_path = tmp_path / "test.mp4"
        video_path.write_bytes(b"test video content")

        avatar = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试",
            original_video_path=video_path,
        )

        cache_key = avatar.cache_key()
        assert cache_key is not None
        assert len(cache_key) == 64  # SHA-256 hex digest

    def test_cache_key_consistency(self, tmp_path):
        """测试缓存键一致性"""
        video_path = tmp_path / "test.mp4"
        video_path.write_bytes(b"test video content")

        avatar1 = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试",
            original_video_path=video_path,
        )

        avatar2 = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试",
            original_video_path=video_path,
        )

        assert avatar1.cache_key() == avatar2.cache_key()

    def test_cache_key_changes_on_modification(self, tmp_path):
        """测试视频修改后缓存键变化"""
        video_path = tmp_path / "test.mp4"
        video_path.write_bytes(b"original content")

        avatar = AvatarMetadata(
            avatar_id="avatar1",
            name="测试人物",
            description="测试",
            original_video_path=video_path,
        )
        original_key = avatar.cache_key()

        # 修改视频
        import time
        time.sleep(0.1)  # 确保修改时间不同
        video_path.write_bytes(b"modified content")

        new_key = avatar.cache_key()
        assert new_key != original_key
