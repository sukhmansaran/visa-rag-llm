"""
Past chats: list, open, continue and delete a user's conversations (GET/DELETE /api/v1/chat/sessions...).

Each test signs up its own users and stores messages directly, so the answers need no model. Every endpoint must
only ever touch the signed-in user's own messages.
"""

from datetime import datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.chat_message import ChatMessage
from tests.test_user_isolation_and_security import _register_and_login

T0 = datetime(2026, 11, 20, 10, 0, 0)


def _turn(user_id: int, session_id: str, question: str, answer: str, at: datetime, **answer_fields):
    return [
        ChatMessage(user_id=user_id, role="user", content=question, session_id=session_id, created_at=at),
        ChatMessage(user_id=user_id, role="assistant", content=answer, session_id=session_id,
                    created_at=at + timedelta(seconds=20), **answer_fields),
    ]


async def _store(db: AsyncSession, *turns):
    for turn in turns:
        db.add_all(turn)
    await db.commit()


@pytest.mark.asyncio
async def test_sessions_listed_newest_first_titled_by_first_question(client: AsyncClient, db_session: AsyncSession):
    user = await _register_and_login(client, "past_chats@test.com")
    await _store(
        db_session,
        _turn(user["id"], "s-old", "How much money do I need for a study permit?", "CAD $22,895 [Source 1]", T0),
        _turn(user["id"], "s-old", "And for a family of four?", "CAD $43,083 [Source 1]", T0 + timedelta(minutes=1)),
        _turn(user["id"], "s-new", "Can I work off campus?", "Up to 24 hours a week [Source 1]", T0 + timedelta(days=1)),
    )

    response = await client.get("/api/v1/chat/sessions", headers=user["headers"])

    assert response.status_code == 200
    sessions = response.json()["sessions"]
    assert [s["session_id"] for s in sessions] == ["s-new", "s-old"]
    # titled by the conversation's first question, not its latest one
    assert sessions[1]["title"] == "How much money do I need for a study permit?"
    assert sessions[1]["messages"] == 4


@pytest.mark.asyncio
async def test_long_first_question_is_shortened_for_the_title(client: AsyncClient, db_session: AsyncSession):
    user = await _register_and_login(client, "long_title@test.com")
    question = "I finished a two-year diploma in Ontario and " + "want to know about my work permit options " * 5
    await _store(db_session, _turn(user["id"], "s1", question, "An answer.", T0))

    title = (await client.get("/api/v1/chat/sessions", headers=user["headers"])).json()["sessions"][0]["title"]

    assert len(title) <= 90 and title.endswith("…")


@pytest.mark.asyncio
async def test_open_session_returns_messages_in_order_with_sources(client: AsyncClient, db_session: AsyncSession):
    user = await _register_and_login(client, "open_chat@test.com")
    source = {"url": "https://www.canada.ca/work-off-campus.html", "title": "Work off campus", "numbers": [1]}
    await _store(db_session, _turn(user["id"], "s1", "Can I work off campus?", "Up to 24 hours a week [Source 1]",
                                   T0, sources={"citations": [source]}, confidence=0.8))

    response = await client.get("/api/v1/chat/sessions/s1", headers=user["headers"])

    assert response.status_code == 200
    body = response.json()
    assert [m["role"] for m in body["messages"]] == ["user", "assistant"]
    assert body["messages"][1]["sources"] == [source]
    assert body["messages"][0]["sources"] == []
    assert body["awaiting_reply"] is False


@pytest.mark.asyncio
async def test_open_session_flags_a_pending_clarifying_question(client: AsyncClient, db_session: AsyncSession):
    user = await _register_and_login(client, "paused_chat@test.com")
    await _store(db_session, _turn(user["id"], "s1", "How much money do I need?", "Are you bringing family members?",
                                   T0, message_metadata={"agent_pause": True}))

    body = (await client.get("/api/v1/chat/sessions/s1", headers=user["headers"])).json()

    assert body["awaiting_reply"] is True


@pytest.mark.asyncio
async def test_delete_session_removes_only_that_conversation(client: AsyncClient, db_session: AsyncSession):
    user = await _register_and_login(client, "delete_chat@test.com")
    await _store(db_session, _turn(user["id"], "s1", "First chat", "Answer one.", T0),
                 _turn(user["id"], "s2", "Second chat", "Answer two.", T0 + timedelta(hours=1)))

    response = await client.delete("/api/v1/chat/sessions/s1", headers=user["headers"])

    assert response.status_code == 204
    assert (await client.get("/api/v1/chat/sessions/s1", headers=user["headers"])).status_code == 404
    listed = (await client.get("/api/v1/chat/sessions", headers=user["headers"])).json()["sessions"]
    assert [s["session_id"] for s in listed] == ["s2"]


@pytest.mark.asyncio
async def test_other_users_conversations_cannot_be_listed_opened_or_deleted(client: AsyncClient,
                                                                            db_session: AsyncSession):
    owner = await _register_and_login(client, "chat_owner@test.com")
    other = await _register_and_login(client, "chat_other@test.com")
    await _store(db_session, _turn(owner["id"], "owners-session", "Owner's private question", "Answer.", T0))

    listed = (await client.get("/api/v1/chat/sessions", headers=other["headers"])).json()["sessions"]
    opened = await client.get("/api/v1/chat/sessions/owners-session", headers=other["headers"])
    deleted = await client.delete("/api/v1/chat/sessions/owners-session", headers=other["headers"])

    assert listed == []
    assert opened.status_code == 404 and "Owner's private question" not in opened.text
    assert deleted.status_code == 404
    remaining = await db_session.scalar(
        select(func.count()).select_from(ChatMessage).where(ChatMessage.session_id == "owners-session"))
    assert remaining == 2


@pytest.mark.asyncio
async def test_sessions_require_sign_in(client: AsyncClient):
    assert (await client.get("/api/v1/chat/sessions")).status_code == 401
    assert (await client.get("/api/v1/chat/sessions/s1")).status_code == 401
    assert (await client.delete("/api/v1/chat/sessions/s1")).status_code == 401
