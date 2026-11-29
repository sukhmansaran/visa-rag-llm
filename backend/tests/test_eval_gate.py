"""The regression gate (scripts/eval_gate.py, M0.8) decides correctly; no Ollama needed."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import eval_gate  # noqa: E402

KEY = "off_campus_work.academic_session_max_hours_per_week"


def run(passed=True, ungrounded=()):
    return {"passed": passed, "ungrounded_numbers": list(ungrounded)}


def result(case_id, passed, runs=None, rules_keys=(), critical=True):
    runs = runs or [run(passed)]
    passes = sum(r["passed"] for r in runs)
    return {"id": case_id, "type": "single", "critical": critical, "rules_keys": list(rules_keys), "passed": passed,
            "passes": passes, "runs": len(runs), "stable": passes in (0, len(runs)), "run_results": runs}


def baseline(cases):
    return {"created": "2026-10-15", "model": "m", "summary": {"passed": 1, "cases": 1},
            "cases": {cid: {"passed": p, "ungrounded": u, "rules_values": rv} for cid, (p, u, rv) in cases.items()}}


def test_a_case_that_used_to_pass_and_now_fails_is_a_regression():
    findings = eval_gate.compare(baseline({"a": (True, False, {})}), [result("a", False)])
    assert findings["regressions"] == ["a (0/1 passed)"]


def test_improvements_and_still_failing_cases_do_not_fail_the_gate():
    findings = eval_gate.compare(baseline({"a": (False, False, {}), "b": (False, False, {})}),
                                 [result("a", True), result("b", False)])
    assert findings["improvements"] == ["a"] and not findings["regressions"]


def test_newly_invented_numbers_are_flagged():
    runs = [run(True, ["1085"]), run(True, ["1085"]), run(True)]
    findings = eval_gate.compare(baseline({"a": (True, False, {})}), [result("a", True, runs)])
    assert findings["new_ungrounded"] == ["a ['1085']"]
    # a case that already invented numbers in the baseline is not a new finding
    findings = eval_gate.compare(baseline({"a": (True, True, {})}), [result("a", True, runs)])
    assert not findings["new_ungrounded"]


def test_a_changed_rule_flags_the_cases_that_depend_on_it():
    current = eval_gate.rule_values([KEY])[KEY]
    unchanged = eval_gate.compare(baseline({"a": (True, False, {KEY: current})}), [result("a", True, rules_keys=[KEY])])
    assert not unchanged["rule_changes"]
    changed = eval_gate.compare(baseline({"a": (True, False, {KEY: current - 4})}), [result("a", True, rules_keys=[KEY])])
    assert changed["rule_changes"] == [f"a ({KEY})"]


def test_new_cases_are_reported_not_gated():
    findings = eval_gate.compare(baseline({}), [result("brand_new", False)])
    assert findings["new_cases"] == ["brand_new"] and not findings["regressions"]


def test_rule_values_resolve_nested_keys():
    values = eval_gate.rule_values([KEY, "proof_of_funds.does_not_exist"])
    assert values[KEY] == 24 and values["proof_of_funds.does_not_exist"] is None


def test_baseline_requires_three_runs_and_the_full_set():
    report = {"summary": {"runs": 1, "model": "m"}, "results": []}
    with pytest.raises(SystemExit, match="--runs 3"):
        eval_gate.build_baseline(report, {})
    report = {"summary": {"runs": 3, "model": "m"}, "results": [result("a", True)]}
    with pytest.raises(SystemExit, match="full set"):
        eval_gate.build_baseline(report, {})


def test_accepting_a_fixed_case_requires_three_runs_and_a_majority_pass():
    base = baseline({"a": (False, False, {}), "b": (True, False, {})})
    versions = {"model_digest": "d", "prompt_version": "p", "rules_version": "r"}
    fixed = {"summary": {"runs": 3}, "results": [result("a", True, [run(True), run(True), run(False)])]}

    assert eval_gate.accept_cases(base, fixed, versions, "2026-10-15") == ["a"]
    assert base["cases"]["a"]["passed"] is True and base["summary"]["passed"] == 2
    assert base["history"][-1]["accepted"] == ["a"] and base["rules_version"] == "r"

    with pytest.raises(SystemExit, match="--runs 3"):
        eval_gate.accept_cases(base, {"summary": {"runs": 1}, "results": []}, versions, "x")
    still_failing = {"summary": {"runs": 3}, "results": [result("b", False, [run(False)] * 3)]}
    with pytest.raises(SystemExit, match="did not pass"):
        eval_gate.accept_cases(base, still_failing, versions, "x")
    unknown = {"summary": {"runs": 3}, "results": [result("zzz", True, [run(True)] * 3)]}
    with pytest.raises(SystemExit, match="not in the baseline"):
        eval_gate.accept_cases(base, unknown, versions, "x")


# ---------------------------------------------------------------- model pins (M0.11)

def _pin_report(status):
    from app.services.model_pins import compare
    installed = {"llama3.2:3b": "b" * 64 if status == "changed" else "a" * 64}
    return compare({"llama3.2:3b": {"digest": "a" * 64}}, installed, {"llama3.2:3b": ["answer"]})


def test_quick_gate_refuses_unpinned_builds():
    message = eval_gate.pin_gate_problem(_pin_report("changed"), full=False)
    assert message.startswith("FAIL") and "llama3.2:3b has changed" in message and "--full" in message


def test_full_run_may_evaluate_a_new_build():
    message = eval_gate.pin_gate_problem(_pin_report("changed"), full=True)
    assert message.startswith("note:") and "evaluates the new builds" in message


def test_pinned_builds_pass_through():
    assert eval_gate.pin_gate_problem(_pin_report("ok"), full=False) == ""


# ---------------------------------------------------------------- page versions (kb_version, 2026-11-29)

WORK = "https://www.canada.ca/work.html"
FEES = "https://ircc.canada.ca/fees.asp"


def with_pages(base, case_id, pages):
    base["cases"][case_id]["page_versions"] = pages
    return base


def test_a_failing_case_whose_page_changed_is_not_called_a_regression_but_still_fails():
    base = with_pages(baseline({"a": (True, False, {})}), "a", {WORK: "old"})
    findings = eval_gate.compare(base, [result("a", False)], snapshot={WORK: "new", FEES: "f"})
    assert findings["changed_page_failures"] == ["a (0/1 passed)"] and not findings["regressions"]
    assert findings["page_changes"] == [f"a ({WORK})"]


def test_a_failing_case_on_unchanged_pages_is_a_regression():
    base = with_pages(baseline({"a": (True, False, {})}), "a", {WORK: "same"})
    findings = eval_gate.compare(base, [result("a", False)], snapshot={WORK: "same"})
    assert findings["regressions"] == ["a (0/1 passed)"] and not findings["changed_page_failures"]


def test_a_page_the_case_read_before_but_not_now_is_still_checked_against_the_snapshot():
    base = with_pages(baseline({"a": (True, False, {})}), "a", {WORK: "old"})
    findings = eval_gate.compare(base, [result("a", False)], snapshot={})   # the page left the knowledge base
    assert findings["changed_page_failures"] and findings["page_changes"] == [f"a ({WORK})"]


def test_a_passing_case_whose_page_changed_is_only_noted():
    base = with_pages(baseline({"a": (True, False, {})}), "a", {WORK: "old"})
    findings = eval_gate.compare(base, [result("a", True)], snapshot={WORK: "new"})
    assert findings["page_changes"] and not findings["changed_page_failures"] and not findings["regressions"]


def test_an_older_baseline_without_page_versions_compares_as_before():
    findings = eval_gate.compare(baseline({"a": (True, False, {})}), [result("a", False)], snapshot={WORK: "x"})
    assert findings["regressions"] == ["a (0/1 passed)"] and not findings["page_changes"]


def test_a_run_during_which_pages_changed_cannot_be_a_baseline():
    report = {"summary": {"runs": 3, "model": "m", "kb_changed_during_run": [WORK]}, "results": []}
    with pytest.raises(SystemExit, match="changed during this run"):
        eval_gate.build_baseline(report, {})


def test_the_report_records_the_pages_each_case_read_and_any_change_during_the_run():
    import eval_rag

    report = {"summary": {}, "results": [
        {"run_results": [{"citations": [WORK + "#hours"], "retrieved": [WORK, FEES]}, {"citations": [], "retrieved": []}]},
        {"run_results": [{"citations": [], "retrieved": []}]}]}
    before, after = {WORK: "w1", FEES: "f1"}, {WORK: "w2", FEES: "f1"}
    eval_rag.add_page_versions(report, before, after, frozen=True)

    assert report["results"][0]["page_versions"] == {FEES: "f1", WORK: "w1"}
    assert report["results"][1]["page_versions"] == {}
    s = report["summary"]
    assert s["kb_changed_during_run"] == [WORK] and s["kb_pages"] == 2 and s["kb_frozen"] is True
    assert report["kb_snapshot"] == before


# ---------------------------------------------------------------- changed pages: main's code on today's pages

def ref_report(kb, **passed):
    return {"ref": {"name": "origin/main"}, "summary": {"kb_version": kb},
            "results": [{"id": i, "passed": p, "passes": 3 if p else 0, "runs": 3} for i, p in passed.items()]}


def test_main_passing_on_todays_pages_makes_it_a_regression_after_all():
    verdict = eval_gate.judge_on_todays_pages(["a"], ref_report("kb1", a=True), "kb1")
    assert verdict["regressions"] == ["a (origin/main passes on today's pages, 3/3)"]
    assert not verdict["outdated_expectations"] and not verdict["cant_judge"]


def test_main_failing_too_means_the_expected_answer_needs_a_re_check_not_the_code():
    verdict = eval_gate.judge_on_todays_pages(["a"], ref_report("kb1", a=False), "kb1")
    assert verdict["outdated_expectations"] and not verdict["regressions"] and not verdict["cant_judge"]


def test_runs_on_different_pages_or_a_missing_case_cannot_be_judged():
    assert eval_gate.judge_on_todays_pages(["a"], ref_report("kb2", a=True), "kb1")["cant_judge"]
    assert eval_gate.judge_on_todays_pages(["a"], ref_report("kb1"), "kb1")["cant_judge"] == [
        "a (not in origin/main's eval set)"]
    assert eval_gate.judge_on_todays_pages(["a"], ref_report(None, a=True), None)["cant_judge"]


def test_case_ids_are_read_from_finding_lines():
    assert eval_gate.case_ids(["distractor_40_hours (0/3 passed)", "b"]) == ["distractor_40_hours", "b"]


def test_main_runs_from_a_temporary_worktree_with_the_live_settings_and_is_cleaned_up(monkeypatch, tmp_path):
    calls = []

    def git(*args):
        calls.append(args)
        return "head" if args == ("rev-parse", "HEAD") else "mainsha" if args[0] == "rev-parse" else ""

    ran = {}

    def run(cmd, cwd, check):
        ran.update(cmd=cmd, cwd=cwd)
        Path(cmd[cmd.index("--out") + 1]).write_text('{"summary": {}, "results": []}', encoding="utf-8")

    monkeypatch.setattr(eval_gate, "_git", git)
    monkeypatch.setattr(eval_gate.subprocess, "run", run)
    report = eval_gate.run_ref_on("origin/main", ["a", "b"], {"model": "m", "agent_mode": "on"}, tmp_path / "r.json")

    assert report["ref"] == {"name": "origin/main", "sha": "mainsha"}
    assert ran["cwd"] == eval_gate.BACKEND                      # .env, vector store and database: the live ones
    assert ran["cmd"][1].endswith(str(Path("backend") / "scripts" / "eval_rag.py")) and "a,b" in ran["cmd"]
    assert calls[0] == ("fetch", "origin", "main")              # what was merged, not a stale local copy
    tree = next(a for a in calls if a[0] == "worktree" and a[1] == "add")[3]
    assert ("worktree", "remove", "--force", tree) in calls and not Path(tree).exists()


def test_nothing_to_compare_when_the_checkout_is_main_itself(monkeypatch, tmp_path):
    monkeypatch.setattr(eval_gate, "_git", lambda *args: "same")
    assert eval_gate.run_ref_on("origin/main", ["a"], {"model": "m"}, tmp_path / "r.json") is None
