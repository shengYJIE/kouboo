import json

import pytest
from sqlalchemy import func, select

from app.models.task import Task
from app.models.user import User


@pytest.fixture
async def other_user(db_session):
    user = User(email="rewrite-other@example.com", hashed_password="test")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.mark.asyncio
async def test_rewrite_project_dispatches_owned_task(client, test_user, auth_headers, db_session):
    headers = auth_headers(test_user.id)
    project = await client.post(
        "/projects",
        json={"title": "Rewrite me", "config_json": json.dumps({"script": "原文"})},
        headers=headers,
    )
    project_id = project.json()["id"]

    response = await client.post(
        f"/projects/{project_id}/rewrite",
        json={"text": "原文", "style_prompt": "自然口语"},
        headers=headers,
    )

    assert response.status_code == 202
    task_id = response.json()["id"]
    task = await db_session.get(Task, task_id)
    assert task is not None
    assert task.owner_user_id == test_user.id
    assert json.loads(task.input_data) == {
        "project_id": project_id,
        "sentences": ["原文"],
        "style_prompt": "自然口语",
    }
    assert await db_session.scalar(select(func.count()).select_from(Task)) == 1


@pytest.mark.asyncio
async def test_rewrite_project_is_owner_scoped(
    client, test_user, other_user, auth_headers, db_session
):
    owner_headers = auth_headers(test_user.id)
    other_headers = auth_headers(other_user.id)
    project = await client.post(
        "/projects", json={"title": "Private"}, headers=owner_headers
    )
    project_id = project.json()["id"]

    response = await client.post(
        f"/projects/{project_id}/rewrite",
        json={"text": "私有文案"},
        headers=other_headers,
    )

    assert response.status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(Task)) == 0
