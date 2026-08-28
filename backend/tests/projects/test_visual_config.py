import json

import pytest
from pydantic import ValidationError

from app.projects.visual_config import sanitize_project_visuals


def test_new_dynamic_template_is_sanitized():
    config = sanitize_project_visuals(
        {
            "subtitle": {
                "enabled": True,
                "template": "yellow_bounce",
                "font_size": 72,
                "color_value": 0xFFFFE044,
                "position": "bottom",
                "ignored": "drop",
            }
        }
    )

    assert config["subtitle"] == {
        "enabled": True,
        "template": "yellow_bounce",
        "font_size": 72,
        "color_value": 0xFFFFE044,
        "position": "bottom",
    }


def test_legacy_template_keeps_legacy_id():
    config = sanitize_project_visuals({"subtitle": {"template": "white_box"}})

    assert config["subtitle"]["template"] == "white_box"


@pytest.mark.parametrize(
    ("legacy", "normalized"),
    [("顶部", "top"), ("居中", "middle"), ("底部", "bottom")],
)
def test_legacy_chinese_position_is_normalized(legacy, normalized):
    config = sanitize_project_visuals({"subtitle": {"position": legacy}})

    assert config["subtitle"]["position"] == normalized


@pytest.mark.parametrize(
    "subtitle",
    [
        {"template": "client_ass_tag"},
        {"font_family": "Arial"},
        {"animation": r"{\\move(0,0,1,1)}"},
        {"font_size": 23},
        {"font_size": 121},
        {"color_value": -1},
        {"color_value": 0x1_0000_0000},
        {"color_value": True},
    ],
)
def test_invalid_subtitle_visual_is_rejected(subtitle):
    with pytest.raises((ValidationError, ValueError)):
        sanitize_project_visuals({"subtitle": subtitle})


@pytest.mark.parametrize(
    "cover",
    [
        {"title": "标题", "title_font_family": "Arial"},
        {"title": "标题", "title_font_size": 23},
        {"title": "标题", "title_font_size": 121},
        {"title": "标题", "title_x": 0.0},
        {"title": "标题", "title_y": 1.0},
        {"title": "标题", "title_color": {"r": 256, "g": 0, "b": 0, "a": 1}},
    ],
)
def test_invalid_cover_visual_is_rejected(cover):
    with pytest.raises((ValidationError, ValueError)):
        sanitize_project_visuals({"cover": cover})


@pytest.mark.asyncio
async def test_cover_title_and_project_title_must_match(
    client,
    test_user,
    auth_headers,
):
    response = await client.post(
        "/projects",
        headers=auth_headers(test_user.id),
        json={
            "title": "项目名",
            "config_json": json.dumps({"cover": {"title": "另一标题"}}),
        },
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_create_project_stores_only_sanitized_visual_fields(
    client,
    test_user,
    auth_headers,
):
    response = await client.post(
        "/projects",
        headers=auth_headers(test_user.id),
        json={
            "title": "项目名",
            "config_json": json.dumps(
                {
                    "script": "保留的文案",
                    "subtitle": {
                        "template": "simple_fade",
                        "position": "底部",
                        "ignored": "drop",
                    },
                    "cover": {"title": "项目名"},
                }
            ),
        },
    )

    assert response.status_code == 201
    stored = json.loads(response.json()["config_json"])
    assert stored["script"] == "保留的文案"
    assert stored["subtitle"]["position"] == "bottom"
    assert "ignored" not in stored["subtitle"]
    assert stored["cover"]["title"] == "项目名"


@pytest.mark.asyncio
async def test_project_update_saves_matching_title_and_cover_atomically(
    client,
    test_user,
    auth_headers,
):
    headers = auth_headers(test_user.id)
    created = await client.post(
        "/projects",
        headers=headers,
        json={
            "title": "旧标题",
            "config_json": json.dumps({"cover": {"title": "旧标题"}}),
        },
    )
    body = created.json()

    response = await client.patch(
        f"/projects/{body['id']}",
        headers=headers,
        json={
            "title": "新标题",
            "config_version": body["config_version"],
            "config_json": json.dumps({"cover": {"title": "新标题"}}),
        },
    )

    assert response.status_code == 200
    assert response.json()["title"] == "新标题"
    assert json.loads(response.json()["config_json"])["cover"]["title"] == "新标题"


@pytest.mark.asyncio
async def test_project_update_rejects_partial_title_change_when_cover_exists(
    client,
    test_user,
    auth_headers,
):
    headers = auth_headers(test_user.id)
    created = await client.post(
        "/projects",
        headers=headers,
        json={
            "title": "旧标题",
            "config_json": json.dumps({"cover": {"title": "旧标题"}}),
        },
    )
    body = created.json()

    response = await client.patch(
        f"/projects/{body['id']}",
        headers=headers,
        json={"title": "新标题", "config_version": body["config_version"]},
    )

    assert response.status_code == 400
    unchanged = await client.get(f"/projects/{body['id']}", headers=headers)
    assert unchanged.json()["title"] == "旧标题"
    assert unchanged.json()["config_version"] == body["config_version"]
