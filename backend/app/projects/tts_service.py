"""TTS 服务 - 任务调度包装器"""

from app.models.task import Task


class TTSService:
    """TTS 服务"""

    def __init__(self, task_dispatcher):
        self.task_dispatcher = task_dispatcher

    async def synthesize_project(self, project_id: int, voice_asset_id: int) -> Task:
        """合成项目语音"""
        return await self.task_dispatcher.dispatch(
            capability="tts",
            payload={"project_id": project_id, "voice_asset_id": voice_asset_id},
            project_id=project_id,
            asset_ids=(voice_asset_id,)
        )
