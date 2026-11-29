"""
Which version of each page the knowledge base holds right now (for evaluations).

The official pages change (IRCC edits a page, the scheduled scrape stores the new text), and an answer that was
right last week can be wrong today for a reason that has nothing to do with the code. To tell the two apart, an
evaluation records the page versions it ran on:

  snapshot(db)        {page url: content hash of its retrievable version} (chunks with status "active")
  fingerprint(snap)   one short id for the whole knowledge base, to compare two runs at a glance
  changed(a, b)       the urls whose version differs between two snapshots (added, removed or edited)

eval_rag takes a snapshot at the start and end of a run (a difference means the run is invalid), and keeps for each
case the versions of the pages it cited; eval_gate compares those with the baseline's (scripts/eval_gate.py).
"""

import hashlib
from typing import Dict, Iterable, List, Mapping
from urllib.parse import urldefrag

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.source import Source
from app.models.vector_chunk import VectorChunk


def page_url(url: str) -> str:
    """A cited url as the knowledge base names the page: no #fragment, no trailing slash."""
    return urldefrag(url or "")[0].rstrip("/")


async def snapshot(db: AsyncSession) -> Dict[str, str]:
    rows = await db.execute(
        select(Source.url, Document.content_hash)
        .join(Document, Document.source_id == Source.id)
        .join(VectorChunk, VectorChunk.document_id == Document.id)
        .where(VectorChunk.status == "active")
        .distinct()
    )
    snap: Dict[str, str] = {}
    for url, content_hash in rows.all():
        key = page_url(url)
        # Two active versions of one page happen only mid-ingestion (old chunks are retired last): keep both visible
        snap[key] = content_hash if key not in snap or snap[key] == content_hash else "|".join(
            sorted({*snap[key].split("|"), content_hash}))
    return dict(sorted(snap.items()))


def fingerprint(snap: Mapping[str, str]) -> str:
    text = "\n".join(f"{url} {h}" for url, h in sorted(snap.items()))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def changed(before: Mapping[str, str], after: Mapping[str, str]) -> List[str]:
    return sorted(url for url in set(before) | set(after) if before.get(url) != after.get(url))


def versions_of(urls: Iterable[str], snap: Mapping[str, str]) -> Dict[str, str]:
    """The versions of the given (cited) pages; a page the knowledge base doesn't hold is "missing"."""
    return {u: snap.get(u, "missing") for u in sorted({page_url(u) for u in urls if u})}
