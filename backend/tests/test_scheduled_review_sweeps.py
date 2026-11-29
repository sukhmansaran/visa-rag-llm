"""
Scheduled page checks go through review (2026-11-29): the 6-hourly scrape of priority-1 pages, and the unscheduled
medium and low ones, are policy-watch sweeps of their tier. They never queue an ingestion: on 2026-11-28 they replaced
twelve pages with no review. An analysis names the evaluation cases that read the changed page. No database here.
"""

import json
from unittest.mock import patch

from app.services import policy_watch
from app.workers import celery_config, periodic_tasks

WORK = "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/work/work-off-campus.html"


def test_each_scheduled_scrape_is_a_review_sweep_of_its_tier():
    seen = []

    async def fake_sweep(db, **kwargs):
        seen.append(kwargs)
        return {"pages": 0}

    with patch.object(policy_watch, "sweep", fake_sweep):
        periodic_tasks.scrape_high_priority_sources_task()
        periodic_tasks.scrape_medium_priority_sources_task()
        periodic_tasks.scrape_low_priority_sources_task()
    assert seen == [{"min_priority": 1, "max_priority": 1}, {"min_priority": 2, "max_priority": 2},
                    {"min_priority": 3, "max_priority": None}]


def test_no_scheduled_task_ingests_pages_directly():
    assert not hasattr(periodic_tasks, "ingest_source_task")
    tasks = {entry["task"] for entry in celery_config.beat_schedule.values()}
    assert "app.workers.tasks.ingest_source_task" not in tasks
    assert "app.workers.periodic_tasks.scrape_medium_priority_sources_task" not in tasks   # the daily sweep covers it
    assert "app.workers.periodic_tasks.policy_watch_task" in tasks


def test_the_analysis_names_the_eval_cases_that_read_the_page(tmp_path):
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps({"cases": {
        "work_term_hours": {"page_versions": {WORK: "h1"}},
        "distractor_40_hours": {"page_versions": {WORK: "h1", "https://other": "h2"}},
        "funds_single": {"page_versions": {"https://other": "h2"}},
        "refused": {}}}), encoding="utf-8")
    assert policy_watch.eval_cases_reading(WORK + "#hours", baseline) == ["distractor_40_hours", "work_term_hours"]
    assert policy_watch.eval_cases_reading("https://unread", baseline) == []
    assert policy_watch.eval_cases_reading(WORK, tmp_path / "missing.json") == []     # a deployment without tests/


def test_the_real_baseline_links_cases_to_pages():
    assert policy_watch.eval_cases_reading(WORK)   # the 2026-11-29 baseline has page versions
