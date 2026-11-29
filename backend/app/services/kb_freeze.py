"""
Knowledge-base freeze: no page is ingested while an evaluation runs.

An evaluation compares answers with a baseline, so the pages behind those answers must not change halfway through.
On 2026-11-28 the 6-hourly scrape re-ingested 12 pages during a full eval run: some cases ran on the old text,
some on the new, and the run could not tell a worse answer from a changed page.

  hold(holder)        while an evaluation runs (eval_rag.main): sets the Redis key kb:freeze, refreshed every
                      TTL/3, released at the end. It expires by itself if the holder crashes.
  current()           the freeze, if any: {"holder", "since", "reason"}. ingest_scraped() checks it before
                      writing and returns status "deferred"; the next scheduled scrape picks the page up.

Fail-open: if Redis is unreachable, nothing is frozen (ingestion must not stop because of Redis). The evaluation's
knowledge-base fingerprint, taken at its start and end, still shows a page that changed during the run.
"""

import asyncio
import json
import logging
import os
import socket
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import AsyncIterator, Optional

from app.core.config import settings
from app.core.loop_local import LoopLocal

logger = logging.getLogger(__name__)

KEY = "kb:freeze"
TTL_S = 900  # a crashed holder frees the knowledge base within 15 minutes

_clients: LoopLocal = LoopLocal()


def _redis():
    import redis.asyncio as aioredis
    return _clients.get_or_create(lambda: aioredis.from_url(
        settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1, decode_responses=True))


async def current() -> Optional[dict]:
    """The freeze in force, or None (also when Redis can't be reached)."""
    try:
        raw = await _redis().get(KEY)
    except Exception as e:
        logger.warning("[KB FREEZE] Redis unavailable, not frozen: %s", type(e).__name__)
        return None
    if not raw:
        return None
    try:
        return json.loads(raw)
    except ValueError:
        return {"holder": "unknown", "since": None, "reason": raw}


async def _set(value: str) -> bool:
    try:
        await _redis().set(KEY, value, ex=TTL_S)
        return True
    except Exception as e:
        logger.warning("[KB FREEZE] could not set the freeze: %s", type(e).__name__)
        return False


async def _release(value: str) -> None:
    """Delete the key only if it is still ours (another holder may have taken it after ours expired)."""
    try:
        client = _redis()
        if await client.get(KEY) == value:
            await client.delete(KEY)
    except Exception as e:
        logger.warning("[KB FREEZE] could not release the freeze: %s", type(e).__name__)


@asynccontextmanager
async def hold(holder: str, reason: str = "evaluation") -> AsyncIterator[bool]:
    """Freeze the knowledge base for the duration of the block. Yields whether the freeze is in force."""
    value = json.dumps({"holder": f"{holder} ({socket.gethostname()} pid {os.getpid()})", "reason": reason,
                        "since": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    held = await _set(value)

    async def keep_alive():
        while True:
            await asyncio.sleep(TTL_S / 3)
            await _set(value)

    refresher = asyncio.create_task(keep_alive()) if held else None
    try:
        yield held
    finally:
        if refresher:
            refresher.cancel()
            try:
                await refresher
            except asyncio.CancelledError:
                pass
            await _release(value)
