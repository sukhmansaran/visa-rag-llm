"""
Knowledge-base freeze (app/services/kb_freeze.py): while an evaluation holds it, no page is ingested and no review
item is approved; it is released at the end, expires if the holder dies, and Redis being down freezes nothing.
No database: Redis is fakeredis, and the ingestion and review checks return before any database call.
"""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fakeredis import FakeAsyncRedis

from app.models.source import Source
from app.services import kb_freeze, review_queue
from app.services.ingestion import ingestion_service


@pytest.fixture
def redis(monkeypatch):
    fake = FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(kb_freeze, "_redis", lambda: fake)
    return fake


@pytest.mark.asyncio
async def test_the_freeze_holds_for_the_block_then_is_released(redis):
    assert await kb_freeze.current() is None
    async with kb_freeze.hold("eval_rag") as held:
        assert held
        frozen = await kb_freeze.current()
        assert frozen["holder"].startswith("eval_rag") and frozen["since"]
        assert 0 < await redis.ttl(kb_freeze.KEY) <= kb_freeze.TTL_S   # expires if the holder dies
    assert await kb_freeze.current() is None


@pytest.mark.asyncio
async def test_releasing_never_removes_another_holders_freeze(redis):
    async with kb_freeze.hold("first"):
        await redis.set(kb_freeze.KEY, '{"holder": "second"}')   # ours expired; another run took it
    assert (await kb_freeze.current())["holder"] == "second"


@pytest.mark.asyncio
async def test_redis_down_freezes_nothing(monkeypatch):
    broken = MagicMock()
    broken.get = AsyncMock(side_effect=ConnectionError("down"))
    broken.set = AsyncMock(side_effect=ConnectionError("down"))
    monkeypatch.setattr(kb_freeze, "_redis", lambda: broken)

    assert await kb_freeze.current() is None
    async with kb_freeze.hold("eval_rag") as held:
        assert held is False


@pytest.mark.asyncio
async def test_a_page_is_not_ingested_while_frozen(redis):
    source = Source(id=7, url="https://www.canada.ca/work.html", name="Work", source_type="official")
    page = {"title": "Work", "extracted_text": "Up to 24 hours a week.", "content_hash": "abc",
            "scraped_at": "2026-11-29T06:00:00"}
    async with kb_freeze.hold("eval_rag"):
        result = await ingestion_service.ingest_scraped(source, page, db=None)   # no database touched
    assert result["status"] == "deferred" and result["reason"] == "kb_frozen"
    assert "eval_rag" in result["detail"]


@pytest.mark.asyncio
async def test_a_review_item_is_not_approved_while_frozen_and_nothing_is_backed_up(redis, monkeypatch):
    item = SimpleNamespace(id=3, status="pending", source_id=7)
    monkeypatch.setattr(review_queue, "_item", AsyncMock(return_value=item))
    db = MagicMock()
    db.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: SimpleNamespace(is_active=True)))
    backup = MagicMock()

    async with kb_freeze.hold("eval_rag"):
        with pytest.raises(review_queue.ReviewError, match="evaluation is running") as refused:
            await review_queue.approve(db, 3, backup=backup)
    assert refused.value.status == 409
    backup.assert_not_called()
    assert item.status == "pending"
