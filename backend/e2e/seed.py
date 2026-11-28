"""
Seed the end-to-end database: three official-style pages, stored through the real ingestion code (chunk, embed with
the stand-in model, Chroma + PostgreSQL) exactly as an approved review stores a page.

Fixtures for the throwaway e2e database only (never the knowledge base). The one figure is the verified 24-hour rule
(app/data/ircc_rules.yaml, IRCC-WORK-2024-24HR), in canada.ca's wording. Refuses to run against any database whose
name isn't the e2e one, so it can't write into development data.
"""

import asyncio
import hashlib
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

E2E_DATABASE = "visa_chatbot_e2e"
BASE = "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada"

PAGES = [
    {
        "url": f"{BASE}/work/work-off-campus.html",
        "title": "Work off campus as an international student",
        "text": (
            "Work off campus as an international student. During academic sessions you can work up to 24 hours "
            "per week off campus. Working more than 24 hours per week is a violation of your study permit "
            "conditions. During scheduled breaks, such as the winter holidays and the summer break, you can work "
            "full-time. You need a social insurance number to work off campus."
        ),
    },
    {
        "url": f"{BASE}/study-permit/get-documents.html",
        "title": "Study permit: get the right documents",
        "text": (
            "Study permit documents. To apply for a study permit you need a letter of acceptance from a designated "
            "learning institution. You also need proof of identity and proof of financial support for your studies "
            "and living costs."
        ),
    },
    {
        "url": f"{BASE}/study-permit/biometrics.html",
        "title": "Give your fingerprints and photo for a study permit",
        "text": (
            "Biometrics for a study permit. Most people applying for a study permit need to give their fingerprints "
            "and photo once they submit the application. You get a letter that tells you where and when to give them."
        ),
    },
]


async def main() -> int:
    from sqlalchemy import select

    from app.core.config import settings
    from app.core.database import AsyncSessionLocal
    from app.models.source import Source
    from app.services.ingestion import ingestion_service

    database = settings.DATABASE_URL.rsplit("/", 1)[-1].split("?")[0]
    if database != E2E_DATABASE:
        print(f"REFUSED: DATABASE_URL points at '{database}', not '{E2E_DATABASE}'", file=sys.stderr)
        return 2

    async with AsyncSessionLocal() as db:
        for page in PAGES:
            source = (await db.execute(select(Source).where(Source.url == page["url"]))).scalar_one_or_none()
            if source is None:
                source = Source(url=page["url"], name=page["title"], country="Canada", source_type="official",
                                authority_tier=1, priority=1, is_active=True)
                db.add(source)
                await db.commit()
                await db.refresh(source)
            result = await ingestion_service.ingest_scraped(source, {
                "url": page["url"], "title": page["title"], "raw_html": None, "extracted_text": page["text"],
                "content_hash": hashlib.sha256(page["text"].encode()).hexdigest(),
                "scraped_at": datetime.utcnow().isoformat()}, db)
            print(f"seeded {page['title']}: {result.get('status')} ({result.get('chunks_created', 0)} chunks)"
                  + (f" reason={result.get('reason')}" if result.get("status") == "error" else ""))
            if result.get("status") == "error":
                return 1
    print(f"chroma: {os.path.abspath(settings.CHROMA_PERSIST_DIRECTORY)}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
