import json

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.models.task import Task
from app.models.user import User
from app.schemas.project import ProjectCopywritingRequest


@pytest.fixture
async def other_user(db_session):
    user = User(email="copywriting-other@example.com", hashed_password="test")
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.mark.asyncio
async def test_copywriting_dispatches_marketing_payload(
    client, test_user, auth_headers, db_session
):
    headers = auth_headers(test_user.id)
    project_response = await client.post(
        "/projects", json={"title": "Marketing"}, headers=headers
    )
    project_id = project_response.json()["id"]

    response = await client.post(
        f"/projects/{project_id}/copywriting",
        json={
            "template": "douyin_short_video",
            "max_length": 200,
            "product_name": "Coffee",
            "selling_points": "Low acid",
            "target_audience": "Office workers",
            "promotion": "Buy one get one",
            "persona_style": "Professional but warm",
        },
        headers=headers,
    )

    assert response.status_code == 202
    task = await db_session.get(Task, response.json()["id"])
    assert task is not None
    payload = json.loads(task.input_data)
    assert payload["mode"] == "marketing_generation"
    assert payload["product_name"] == "Coffee"
    assert payload["template"] == "douyin_short_video"


@pytest.mark.asyncio
async def test_copywriting_is_owner_scoped(
    client, test_user, other_user, auth_headers, db_session
):
    owner_headers = auth_headers(test_user.id)
    other_headers = auth_headers(other_user.id)
    project = await client.post(
        "/projects", json={"title": "Private"}, headers=owner_headers
    )

    response = await client.post(
        f"/projects/{project.json()['id']}/copywriting",
        json={
            "template": "douyin_short_video",
            "max_length": 200,
            "product_name": "Coffee",
        },
        headers=other_headers,
    )

    assert response.status_code == 404
    assert await db_session.scalar(select(func.count()).select_from(Task)) == 0


def test_copywriting_request_rejects_invalid_lengths():
    with pytest.raises(ValidationError):
        ProjectCopywritingRequest(
            template="douyin_short_video", max_length=49, product_name="Coffee"
        )
