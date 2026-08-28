"""转写服务 - 任务调度包装器"""

from app.models.task import Task


class TranscriptionService:
    """转写服务"""

    def __init__(self, task_dispatcher):
        self.task_dispatcher = task_dispatcher

    async def transcribe_asset(self, asset_id: int, project_id: int) -> Task:
        """转写音频资产"""
        return await self.task_dispatcher.dispatch(
            capability="asr",
            payload={"asset_id": asset_id, "project_id": project_id},
            project_id=project_id,
            asset_ids=(asset_id,)
        )
