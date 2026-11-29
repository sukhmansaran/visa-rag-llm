"""
SOP drafts API: the streamed draft (POST /documents/sop/generate/stream), the details and title stored with each draft,
and the list of drafts. The model is replaced: stream_sop is patched where the router uses it.
"""

import json
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, patch

import pytest

from app.services.sop_generator import SOPGenerationError

BODY = {
    "university": "University of Toronto", "program": "MEng Electrical and Computer Engineering", "level": "Masters",
    "experience": "Two years as a firmware developer", "goals": "Design medical devices", "research": "  ",
}
DRAFT = "I want to design medical devices. " * 60


async def _user_with_profile(client, email):
    token = (await client.post("/api/v1/auth/signup", json={"email": email, "password": "testpass123"})).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    await client.put("/api/v1/profile", json={"first_name": "A", "education_level": "bachelor", "field_of_study": "EE"},
                     headers=headers)
    return headers


def _events(text: str):
    return [json.loads(line[6:]) for line in text.splitlines() if line.startswith("data: ")]


@pytest.fixture
def drafts_saved_in_the_test_db(db_session):
    """The stream saves its draft in its own session; in tests that must be the test database's."""
    @asynccontextmanager
    async def session():
        yield db_session

    with patch("app.api.v1.documents.AsyncSessionLocal", session):
        yield


def _fake_stream(*events, error=None):
    async def fake(*_args, **_kwargs):
        for event in events:
            yield event
        if error:
            raise error
    return fake


@pytest.mark.asyncio
async def test_stream_sends_the_words_then_the_saved_draft(client, drafts_saved_in_the_test_db):
    headers = await _user_with_profile(client, "sop-stream@example.com")
    fake = _fake_stream(("chunk", "I want to "), ("chunk", "design devices."), ("done", DRAFT))
    with patch("app.api.v1.documents.stream_sop", fake):
        response = await client.post("/api/v1/documents/sop/generate/stream", json=BODY, headers=headers)

    assert response.status_code == 200 and "no-transform" in response.headers["cache-control"]
    events = _events(response.text)
    assert [e["type"] for e in events] == ["chunk", "chunk", "done"]
    document = events[-1]["document"]
    assert document["content"] == DRAFT
    assert document["title"] == "Master's degree · MEng Electrical and Computer Engineering · University of Toronto"
    # what the student entered is kept with the draft; blank answers aren't
    assert document["details"]["experience"] == "Two years as a firmware developer"
    assert document["details"]["level"] == "Masters" and "research" not in document["details"]


@pytest.mark.asyncio
async def test_a_failed_stream_says_so_and_saves_nothing(client, drafts_saved_in_the_test_db):
    headers = await _user_with_profile(client, "sop-stream-fail@example.com")
    fake = _fake_stream(("chunk", "Too short."), error=SOPGenerationError("too short (2 words)"))
    with patch("app.api.v1.documents.stream_sop", fake):
        response = await client.post("/api/v1/documents/sop/generate/stream", json=BODY, headers=headers)

    events = _events(response.text)
    assert events[-1] == {"type": "error", "message": "The SOP draft could not be completed. Please try again."}
    assert "too short (2 words)" not in response.text
    listed = await client.get("/api/v1/documents?document_type=sop", headers=headers)
    assert listed.json() == []


@pytest.mark.asyncio
async def test_stream_without_a_profile_is_a_plain_400(client):
    token = (await client.post("/api/v1/auth/signup", json={"email": "sop-noprofile@example.com",
                                                            "password": "testpass123"})).json()["access_token"]
    response = await client.post("/api/v1/documents/sop/generate/stream", json=BODY,
                                 headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 400 and "Profile not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_several_drafts_are_kept_and_listed_by_title(client):
    headers = await _user_with_profile(client, "sop-many@example.com")
    with patch("app.api.v1.documents.generate_sop", new_callable=AsyncMock, return_value=DRAFT):
        for school, program in (("UBC", "MSc Computer Science"), ("McGill", "MEng Mechanical")):
            r = await client.post("/api/v1/documents/sop/generate", headers=headers,
                                  json={"university": school, "program": program})
            assert r.status_code == 201

    listed = (await client.get("/api/v1/documents?document_type=sop", headers=headers)).json()
    # newest first; the level comes from the profile ("bachelor") when the form doesn't give one
    assert [d["title"] for d in listed] == ["Bachelor's degree · MEng Mechanical · McGill",
                                            "Bachelor's degree · MSc Computer Science · UBC"]
    assert all(d["updated_at"] for d in listed)


@pytest.mark.asyncio
async def test_empty_school_or_program_is_refused(client):
    headers = await _user_with_profile(client, "sop-empty@example.com")
    r = await client.post("/api/v1/documents/sop/generate/stream", json={"university": "", "program": "MSc"},
                          headers=headers)
    assert r.status_code == 422
