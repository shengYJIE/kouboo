"""人物库管理服务 - 任务调度包装器"""

from app.models.task import Task


class AvatarService:
    """人物库管理服务"""

    def __init__(self, task_dispatcher):
        self.task_dispatcher = task_dispatcher

    async def prepare_avatar(self, asset_id: int) -> Task:
        """准备人物资产"""
        return await self.task_dispatcher.dispatch(
            capability="avatar",
            payload={"asset_id": asset_id},
            project_id=None,
            asset_ids=(asset_id,)
        )
