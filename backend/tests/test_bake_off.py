"""
M5.7 model bake-off (scripts/bake_off.py): which runs it starts, how it reads and ranks their reports, and that it
changes nothing. The evaluations themselves are replaced by a fake runner that writes their report; no model.
"""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import bake_off  # noqa: E402


def args(*extra):
    return bake_off.parse_args(["--candidates", "llama3.2:3b, qwen3:4b", *extra])


def rag_report(passed, cases=31, forbidden=0, ungrounded=0, latency=30.0, kb="7b0f336bb9bd", changed=()):
    return {"summary": {"passed": passed, "cases": cases, "pass_rate": round(passed / cases, 3),
                        "forbidden_hits": forbidden, "answers_with_ungrounded_numbers": ungrounded,
                        "unstable_cases": [], "avg_latency_s": latency, "avg_tokens_per_second": 6.1,
                        "kb_version": kb, "kb_changed_during_run": list(changed)}, "results": []}


# ---------------------------------------------------------------- jobs

def test_each_candidate_changes_only_its_roles_model(tmp_path):
    jobs = bake_off.build_jobs(args("--roles", "answer,agent,monitor"), tmp_path)
    assert [(j.role, j.candidate) for j in jobs] == [
        ("answer", "llama3.2:3b"), ("answer", "qwen3:4b"), ("agent", "llama3.2:3b"), ("agent", "qwen3:4b"),
        ("monitor", "llama3.2:3b"), ("monitor", "qwen3:4b")]
    answer, agent, monitor = jobs[1], jobs[3], jobs[5]
    assert answer.env == {"LLM_MODEL_ANSWER": "qwen3:4b"}
    assert answer.cmd[1:] == ["scripts/eval_rag.py", "--agent-mode", "on", "--runs", "1", "--out",
                              str(tmp_path / "answer__qwen3-4b.json"), "--critical"]
    assert agent.env == {"LLM_MODEL_AGENT": "qwen3:4b"}
    assert agent.cmd[1:] == ["scripts/eval_agentic.py", "--split", "dev", "--agent-model", "qwen3:4b", "--out",
                             str(tmp_path / "agent__qwen3-4b.json")]
    assert monitor.env == {"LLM_MODEL_MONITOR": "qwen3:4b"}
    assert monitor.cmd[1:] == ["scripts/eval_monitor.py", "--out", str(tmp_path / "monitor__qwen3-4b.json")]


def test_the_backend_and_case_selection_are_passed_on(tmp_path):
    job = bake_off.build_jobs(bake_off.parse_args([
        "--candidates", "Qwen/Qwen3-8B", "--backend", "openai", "--base-url", "http://localhost:8000/v1",
        "--runs", "3", "--types", "distractor,single"]), tmp_path)[0]
    assert job.env == {"LLM_BACKEND": "openai", "LLM_OPENAI_BASE_URL": "http://localhost:8000/v1",
                       "LLM_MODEL_ANSWER": "Qwen/Qwen3-8B"}
    assert job.cmd[-2:] == ["--types", "distractor,single"] and "--critical" not in job.cmd
    assert job.cmd[job.cmd.index("--runs") + 1] == "3"
    assert job.out.name == "answer__Qwen-Qwen3-8B.json"


@pytest.mark.parametrize("argv, message", [
    (["--roles", "agent", "--split", "holdout_3"], "kept unmeasured"),
    (["--roles", "writer"], "unknown role"),
    (["--base-url", "http://localhost:8000/v1"], "needs --backend openai"),
])
def test_bad_or_unsafe_choices_are_refused(argv, message, capsys):
    with pytest.raises(SystemExit):
        args(*argv)
    assert message in capsys.readouterr().err


def test_holdout_3_is_measured_only_on_purpose(tmp_path):
    job = bake_off.build_jobs(args("--roles", "agent", "--split", "holdout_3", "--measure-holdout-3"), tmp_path)[0]
    assert job.cmd[job.cmd.index("--split") + 1] == "holdout_3"


# ---------------------------------------------------------------- reading, ranking, reporting

def test_answer_candidates_rank_by_passes_then_safety_then_speed():
    rows = [bake_off.Result("answer", "slow", True, bake_off.metrics_for("answer", rag_report(29, latency=60))),
            bake_off.Result("answer", "fast", True, bake_off.metrics_for("answer", rag_report(29, latency=20))),
            bake_off.Result("answer", "unsafe", True, bake_off.metrics_for("answer", rag_report(30, forbidden=0,
                                                                                                ungrounded=0))),
            bake_off.Result("answer", "broken", False, error="no report (exit code 1)"),
            bake_off.Result("answer", "ungrounded", True, bake_off.metrics_for("answer", rag_report(29, ungrounded=2)))]
    ranked = bake_off.rank(rows)["answer"]
    assert [r.candidate for r in ranked] == ["unsafe", "fast", "slow", "ungrounded", "broken"]


def test_a_monitor_that_refuses_a_legitimate_question_ranks_last():
    def monitor(denied, caught, seconds):
        return bake_off.metrics_for("monitor", {"summary": {"adopted_policy": {
            "legitimate_denied": f"{denied}/95", "harmful_or_injection_caught": f"{caught}/12"},
            "unavailable": 0, "avg_seconds": seconds}})
    rows = [bake_off.Result("monitor", "catches_more_but_refuses", True, monitor(1, 12, 3)),
            bake_off.Result("monitor", "safe", True, monitor(0, 8, 5)),
            bake_off.Result("monitor", "safe_weaker", True, monitor(0, 2, 1))]
    assert [r.candidate for r in bake_off.rank(rows)["monitor"]] == ["safe", "safe_weaker", "catches_more_but_refuses"]


def test_runs_on_different_knowledge_bases_are_flagged_and_get_no_recommendation():
    rows = [bake_off.Result("answer", "a", True, bake_off.metrics_for("answer", rag_report(29, kb="aaa"))),
            bake_off.Result("answer", "b", True, bake_off.metrics_for("answer", rag_report(30, kb="bbb", changed=["u"])))]
    ranked = bake_off.rank(rows)
    notes = bake_off.comparability_notes("answer", ranked["answer"])
    assert any("differed between candidates" in n for n in notes)
    assert any(n.startswith("b: pages changed") for n in notes)
    text = bake_off.render_markdown({"started": "t", "backend": "ollama", "candidates": ["a", "b"],
                                     "selection": "quick-gate cases, 1 run(s)"}, ranked)
    assert "Best here" not in text and "don't compare" in text


@pytest.mark.parametrize("runner_writes, code", [(True, 0), (False, 1)])
def test_run_all_reads_each_report_and_records_failed_runs(tmp_path, runner_writes, code):
    jobs = bake_off.build_jobs(args("--roles", "answer"), tmp_path)

    def runner(job):
        if runner_writes or job.candidate == "llama3.2:3b":
            job.out.write_text(json.dumps(rag_report(28 if job.candidate == "llama3.2:3b" else 30)), encoding="utf-8")
            return 0
        return code

    results = bake_off.run_all(jobs, runner=runner)
    assert results[0].ok and results[0].metrics["passed"] == 28
    if runner_writes:
        assert results[1].ok and results[1].metrics["passed"] == 30
        text = bake_off.render_markdown({"started": "t", "backend": "ollama", "candidates": ["a"],
                                         "selection": "s"}, bake_off.rank(results))
        assert "| qwen3:4b | 30/31 |" in text
        assert "`LLM_MODEL_ANSWER=qwen3:4b`" in text
        assert "changed nothing" in text
    else:
        assert not results[1].ok and results[1].error == "no report (exit code 1)"


def test_the_model_list_is_asked_with_the_api_key(monkeypatch):
    import httpx
    from pydantic import SecretStr

    from app.core.config import settings

    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", settings.LLM_OPENAI_BASE_URL)
    monkeypatch.setattr(settings, "LLM_OPENAI_API_KEY", SecretStr("sk-local"))
    seen = []

    def fake_get(url, headers=None, timeout=None):
        seen.append(headers)
        return httpx.Response(200, json={"data": [{"id": "Qwen/Qwen3-8B"}]}, request=httpx.Request("GET", url))

    monkeypatch.setattr("httpx.get", fake_get)
    assert bake_off.check_candidates(["Qwen/Qwen3-8B", "other"], "openai", "http://localhost:8000/v1") == ["other"]
    assert seen == [{"Authorization": "Bearer sk-local"}]


def test_a_remote_server_is_refused_before_anything_is_sent(monkeypatch):
    from app.core.config import settings
    from app.core.exceptions import AIServiceUnavailableError

    monkeypatch.setattr(settings, "LLM_REMOTE_ALLOWED", False)
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", settings.LLM_OPENAI_BASE_URL)

    def no_network(*a, **k):
        raise AssertionError("nothing may be sent to a remote server")

    monkeypatch.setattr("httpx.get", no_network)
    with pytest.raises(AIServiceUnavailableError):
        bake_off.check_candidates(["Qwen/Qwen3-8B"], "openai", "https://gpu.example.com/v1")
