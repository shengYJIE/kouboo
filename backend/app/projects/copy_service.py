"""文案改写服务 - 任务调度包装器"""

from app.models.task import Task


class CopyService:
    """文案改写服务"""

    def __init__(self, task_dispatcher):
        self.task_dispatcher = task_dispatcher

    async def rewrite_project(
        self,
        project_id: int,
        text: str,
        style_prompt: str | None = None,
    ) -> Task:
        """改写项目文案"""
        return await self.task_dispatcher.dispatch(
            capability="rewrite",
            payload={
                "project_id": project_id,
                "sentences": [text],
                "style_prompt": style_prompt,
            },
            project_id=project_id,
            asset_ids=()
        )

    async def generate_copywriting(
        self,
        project_id: int,
        *,
        template: str,
        max_length: int,
        product_name: str,
        selling_points: str | None = None,
        target_audience: str | None = None,
        promotion: str | None = None,
        persona_style: str | None = None,
    ) -> Task:
        """Queue a structured marketing-copy generation task."""
        return await self.task_dispatcher.dispatch(
            capability="rewrite",
            payload={
                "project_id": project_id,
                "mode": "marketing_generation",
                "template": template,
                "max_length": max_length,
                "product_name": product_name,
                "selling_points": selling_points,
                "target_audience": target_audience,
                "promotion": promotion,
                "persona_style": persona_style,
            },
            project_id=project_id,
            asset_ids=(),
        )
