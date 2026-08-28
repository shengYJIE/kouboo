"""唇形同步服务 - 任务调度包装器"""

from app.models.task import Task


class LipsyncService:
    """唇形同步服务"""

    def __init__(self, task_dispatcher):
        self.task_dispatcher = task_dispatcher

    async def synthesize_project(self, project_id: int, avatar_asset_id: int) -> Task:
        """合成项目唇形"""
        return await self.task_dispatcher.dispatch(
            capability="lipsync",
            payload={"project_id": project_id, "avatar_asset_id": avatar_asset_id},
            project_id=project_id,
            asset_ids=(avatar_asset_id,)
        )

    async def render_project(self, project_id: int) -> Task:
        """渲染项目"""
        return await self.task_dispatcher.dispatch(
            capability="render",
            payload={"project_id": project_id},
            project_id=project_id,
            asset_ids=()
        )
