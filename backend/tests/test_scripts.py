"""Script API 测试"""
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.script import Script


@pytest.fixture
async def test_user(db_session: AsyncSession) -> User:
    """创建测试用户"""
    from app.services.password import hash_password
    user = User(email="script@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
async def test_user2(db_session: AsyncSession) -> User:
    """创建第二个测试用户"""
    from app.services.password import hash_password
    user = User(email="script2@test.com", hashed_password=hash_password("password123"))
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest.fixture
def auth_headers(test_user: User) -> dict:
    """生成认证头"""
    from app.services.token import create_access_token
    token = create_access_token(test_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def auth_headers2(test_user2: User) -> dict:
    """生成第二个用户的认证头"""
    from app.services.token import create_access_token
    token = create_access_token(test_user2.id)
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_script(client: AsyncClient, auth_headers: dict, test_user: User):
    """测试创建脚本"""
    response = await client.post(
        "/scripts",
        json={
            "title": "测试脚本",
            "content": "这是一段测试内容",
            "voice_id": "voice_001"
        },
        headers=auth_headers
    )

    assert response.status_code == 201
    data = response.json()
    assert data["owner_user_id"] == test_user.id
    assert data["title"] == "测试脚本"
    assert data["content"] == "这是一段测试内容"
    assert data["voice_id"] == "voice_001"


@pytest.mark.asyncio
async def test_get_script(client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession):
    """测试获取脚本详情"""
    script = Script(
        owner_user_id=test_user.id,
        title="测试脚本",
        content="测试内容"
    )
    db_session.add(script)
    await db_session.commit()
    await db_session.refresh(script)

    response = await client.get(f"/scripts/{script.id}", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == script.id
    assert data["title"] == "测试脚本"


@pytest.mark.asyncio
async def test_get_script_cross_user_isolation(
    client: AsyncClient,
    auth_headers: dict,
    auth_headers2: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试跨用户隔离"""
    script = Script(
        owner_user_id=test_user.id,
        title="用户1的脚本",
        content="内容"
    )
    db_session.add(script)
    await db_session.commit()
    await db_session.refresh(script)

    # 用户 2 尝试访问用户 1 的脚本
    response = await client.get(f"/scripts/{script.id}", headers=auth_headers2)

    assert response.status_code == 404
    assert response.json()["detail"] == "脚本不存在"


@pytest.mark.asyncio
async def test_list_scripts(client: AsyncClient, auth_headers: dict, test_user: User, db_session: AsyncSession):
    """测试获取脚本列表"""
    for i in range(3):
        script = Script(
            owner_user_id=test_user.id,
            title=f"脚本{i}",
            content=f"内容{i}"
        )
        db_session.add(script)
    await db_session.commit()

    response = await client.get("/scripts", headers=auth_headers)

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 3


@pytest.mark.asyncio
async def test_update_script(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试更新脚本"""
    script = Script(
        owner_user_id=test_user.id,
        title="原标题",
        content="原内容"
    )
    db_session.add(script)
    await db_session.commit()
    await db_session.refresh(script)

    response = await client.put(
        f"/scripts/{script.id}",
        json={
            "title": "新标题",
            "content": "新内容"
        },
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "新标题"
    assert data["content"] == "新内容"


@pytest.mark.asyncio
async def test_delete_script(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试删除脚本"""
    script = Script(
        owner_user_id=test_user.id,
        title="待删除脚本",
        content="内容"
    )
    db_session.add(script)
    await db_session.commit()
    await db_session.refresh(script)

    response = await client.delete(f"/scripts/{script.id}", headers=auth_headers)

    assert response.status_code == 204

    # 验证已删除
    response = await client.get(f"/scripts/{script.id}", headers=auth_headers)
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_generate_video_from_script(
    client: AsyncClient,
    auth_headers: dict,
    test_user: User,
    db_session: AsyncSession
):
    """测试根据脚本生成视频"""
    script = Script(
        owner_user_id=test_user.id,
        title="视频脚本",
        content="这是视频内容",
        voice_id="voice_001"
    )
    db_session.add(script)
    await db_session.commit()
    await db_session.refresh(script)

    response = await client.post(
        f"/scripts/{script.id}/generate",
        headers=auth_headers
    )

    assert response.status_code == 200
    data = response.json()
    assert data["owner_user_id"] == test_user.id
    assert data["task_type"] == "video_generation"
    assert data["status"] == "pending"
    assert "script_id" in data["input_data"]


@pytest.mark.asyncio
async def test_create_script_without_auth(client: AsyncClient):
    """测试未认证访问"""
    response = await client.post(
        "/scripts",
        json={
            "title": "测试",
            "content": "内容"
        }
    )

    assert response.status_code == 403
