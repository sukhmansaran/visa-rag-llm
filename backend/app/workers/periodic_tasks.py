"""
Periodic Celery tasks for scheduled operations.
"""

import asyncio
from datetime import datetime, timedelta
from sqlalchemy import select
from app.workers.celery_app import celery_app
from app.workers.async_runner import run_async
from app.core.database import AsyncSessionLocal
from app.models.source import Source
from app.workers.tasks import detect_changes_task


def _sweep_tier(min_priority, max_priority):
    """A policy-watch sweep of one priority tier: changed pages wait in the review queue with an analysis; nothing is
    ingested. Until 2026-11-29 these tasks queued ingest_source_task for every page, which replaced a changed page's
    text with no review (twelve pages on 2026-11-28, in the middle of an evaluation)."""
    from app.services import policy_watch

    async def run():
        async with AsyncSessionLocal() as db:
            report = await policy_watch.sweep(db, min_priority=min_priority, max_priority=max_priority)
        report["timestamp"] = datetime.utcnow().isoformat()
        return report

    return run_async(run())


@celery_app.task
def scrape_high_priority_sources_task():
    """Priority-1 pages, every 6 hours: a review sweep (see _sweep_tier)."""
    return _sweep_tier(1, 1)


@celery_app.task
def scrape_medium_priority_sources_task():
    """Priority-2 pages: a review sweep. Not scheduled; the daily policy-watch sweep covers every page."""
    return _sweep_tier(2, 2)


@celery_app.task
def scrape_low_priority_sources_task():
    """Priority 3 and lower: a review sweep. Not scheduled; the daily policy-watch sweep covers every page."""
    return _sweep_tier(3, None)


@celery_app.task
def detect_changes_all_sources_task():
    """Check all sources for changes."""
    
    async def run():
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Source)
                .where(Source.is_active == True)
            )
            sources = result.scalars().all()
            
            count = 0
            for source in sources:
                # Only check if last scraped
                if source.last_scraped_at:
                    detect_changes_task.delay(source.id)
                    count += 1
            
            return {
                "status": "queued",
                "sources_checked": count,
                "timestamp": datetime.utcnow().isoformat()
            }
    
    return run_async(run())


@celery_app.task
def cleanup_old_logs_task():
    """Clean up old log files (older than 30 days)."""
    
    import os
    from pathlib import Path
    
    log_dir = Path("logs")
    if not log_dir.exists():
        return {"status": "skipped", "reason": "log directory not found"}
    
    cutoff_date = datetime.now() - timedelta(days=30)
    deleted_count = 0
    
    for log_file in log_dir.glob("*.log.*"):  # Rotated logs
        if log_file.stat().st_mtime < cutoff_date.timestamp():
            log_file.unlink()
            deleted_count += 1
    
    return {
        "status": "completed",
        "files_deleted": deleted_count,
        "timestamp": datetime.utcnow().isoformat()
    }


@celery_app.task
def send_weekly_digest_task():
    """Send weekly digest to users with watchlist updates."""
    
    async def run():
        async with AsyncSessionLocal() as db:
            from sqlalchemy import select, distinct
            from app.models.watchlist import Watchlist
            from app.models.notification import Notification
            from app.models.user import User
            
            # Get users with watchlist items
            result = await db.execute(
                select(distinct(Watchlist.user_id))
            )
            user_ids = [row[0] for row in result.all()]
            
            digest_count = 0
            for user_id in user_ids:
                # Get unread notifications from last week
                week_ago = datetime.utcnow() - timedelta(days=7)
                result = await db.execute(
                    select(Notification)
                    .where(Notification.user_id == user_id)
                    .where(Notification.is_read == False)
                    .where(Notification.created_at >= week_ago)
                )
                notifications = result.scalars().all()
                
                if notifications:
                    # TODO: Send email digest
                    # For now, just create a summary notification
                    summary = Notification(
                        user_id=user_id,
                        title="Weekly Digest",
                        message=f"You have {len(notifications)} unread updates this week.",
                        notification_type="system"
                    )
                    db.add(summary)
                    digest_count += 1
            
            await db.commit()
            
            return {
                "status": "completed",
                "digests_sent": digest_count,
                "timestamp": datetime.utcnow().isoformat()
            }
    
    return run_async(run())


@celery_app.task
def purge_agent_checkpoints_task():
    """Delete paused agent runs nobody answered, after AGENT_CHECKPOINT_RETENTION_HOURS (M5.4, D7)."""
    from app.agent import checkpoints
    from app.workers.async_runner import agent_loop_factory

    return run_async(checkpoints.purge(), loop_factory=agent_loop_factory())


@celery_app.task
def policy_watch_task():
    """Policy watch (M7): fetch every registry page, queue the changed ones for review with an analysis."""
    from app.services import policy_watch

    async def run():
        async with AsyncSessionLocal() as db:
            return await policy_watch.sweep(db)

    return run_async(run())


@celery_app.task
def purge_old_traces_task():
    """Delete request traces older than TRACE_RETENTION_DAYS (M0.5, retention decision D7)."""
    from app.services.tracing import purge_old_traces

    async def run():
        async with AsyncSessionLocal() as db:
            deleted = await purge_old_traces(db)
        return {"deleted": deleted}

    return run_async(run())
