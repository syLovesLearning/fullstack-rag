"""012b 会话线程 REST 接口 — 不可篡改考卷（TC-01 ~ TC-03，ACI 路标）。

使用 `app.dependency_overrides[get_chat_repo]` + `TestClient(app)`（纯内存 Fake Repo，不连 PG）。
"""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
import pytest

from src.api.deps import create_access_token, get_chat_repo
from src.main import app
from src.schemas.auth import AuthContext

THREADS_URL = "/api/v1/rag/threads"


class _FakeChatRepo:
    """内存版 ChatRepo：精确复刻 012a 契约的归属校验与 404 语义。"""

    def __init__(self) -> None:
        self.threads: dict[UUID, dict] = {}

    async def list_threads(self, user_id: UUID, limit: int = 10) -> list[dict]:
        return [t for t in self.threads.values() if t["user_id"] == user_id][:limit]

    async def create_thread(self, user_id: UUID, title: str = "新会话") -> dict:
        now = datetime.now(timezone.utc)
        thread = {
            "id": uuid4(), "user_id": user_id, "title": title,
            "created_at": now, "updated_at": now, "messages": [],
        }
        self.threads[thread["id"]] = thread
        return thread

    async def get_thread(self, thread_id: UUID, user_id: UUID, msg_limit: int = 20) -> dict | None:
        thread = self.threads.get(thread_id)
        return thread if thread and thread["user_id"] == user_id else None

    async def add_message(self, thread_id: UUID, user_id: UUID, data: dict) -> dict | None:
        thread = self.threads.get(thread_id)
        if not thread or thread["user_id"] != user_id:
            return None
        message = {
            "id": uuid4(), "thread_id": thread_id,
            "created_at": datetime.now(timezone.utc), **data,
        }
        thread["messages"].insert(0, message)
        return message

    async def delete_thread(self, thread_id: UUID, user_id: UUID) -> bool:
        thread = self.threads.get(thread_id)
        if not thread or thread["user_id"] != user_id:
            return False
        self.threads.pop(thread_id, None)
        return True


def _token(user_id: UUID, username: str) -> dict[str, str]:
    auth = AuthContext(user_id=user_id, username=username, role="user", groups=["public"])
    return {"Authorization": f"Bearer {create_access_token(auth)}"}


@pytest.fixture
def fake_repo():
    repo = _FakeChatRepo()
    app.dependency_overrides[get_chat_repo] = lambda: repo
    yield repo
    app.dependency_overrides.clear()


# ------------------------------ TC-01 ------------------------------

def test_tc01_unauthorized_blocked(fake_repo) -> None:
    resp = TestClient(app).get(THREADS_URL)
    assert resp.status_code == 401, f"TC-01 未带 Token 必须 401，实际 {resp.status_code}"


# ------------------------------ TC-02 ------------------------------

def test_tc02_crud_full_chain(fake_repo) -> None:
    client = TestClient(app)
    headers = _token(uuid4(), "user_a")

    created = client.post(THREADS_URL, headers=headers, json={"title": "新会话"})
    assert created.status_code == 200, f"TC-02 创建线程应 200，实际 {created.status_code}"
    thread_id = created.json()["id"]

    msg = client.post(f"{THREADS_URL}/{thread_id}/messages", headers=headers,
                      json={"mode": "ask", "question": "未签合同双倍工资怎么算", "answer": "按月支付双倍"})
    assert msg.status_code == 200, f"TC-02 追加消息应 200，实际 {msg.status_code}"
    assert msg.json()["thread_id"] == thread_id and msg.json()["question"] == "未签合同双倍工资怎么算", \
        "TC-02 消息应归属该线程且问题原文一致"

    listed = client.get(THREADS_URL, headers=headers)
    assert listed.status_code == 200, f"TC-02 列表应 200，实际 {listed.status_code}"
    assert len(listed.json()) == 1 and len(listed.json()[0]["messages"]) == 1, "TC-02 列表应含 1 线程 1 消息"

    single = client.get(f"{THREADS_URL}/{thread_id}", headers=headers)
    assert single.status_code == 200 and single.json()["id"] == thread_id, "TC-02 单查本人线程应 200"

    deleted = client.delete(f"{THREADS_URL}/{thread_id}", headers=headers)
    assert deleted.status_code == 200 and deleted.json() == {"deleted": True}, "TC-02 删除应 200 且返回 deleted=True"


# ------------------------------ TC-03 ------------------------------

def test_tc03_cross_user_404_isolation(fake_repo) -> None:
    client = TestClient(app)
    headers_a = _token(uuid4(), "user_a")
    headers_b = _token(uuid4(), "user_b")

    created = client.post(THREADS_URL, headers=headers_a, json={"title": "A 的会话"})
    assert created.status_code == 200, "TC-03 前置：A 创建线程应 200"
    thread_id = created.json()["id"]

    assert client.get(f"{THREADS_URL}/{thread_id}", headers=headers_b).status_code == 404, \
        "TC-03 B 访问 A 线程必须 404"
    assert client.post(f"{THREADS_URL}/{thread_id}/messages", headers=headers_b,
                       json={"question": "越权写入"}).status_code == 404, "TC-03 B 向 A 线程写消息必须 404"
    assert client.delete(f"{THREADS_URL}/{thread_id}", headers=headers_b).status_code == 404, \
        "TC-03 B 删除 A 线程必须 404"

    assert client.get(f"{THREADS_URL}/{thread_id}", headers=headers_a).status_code == 200, \
        "TC-03 A 的线程应完好"
