"""
Answer-quality regression gate (M0.8). Exit code 0 = PASS, 1 = FAIL.

Compares a fresh evaluation with the stored baseline (tests/data/rag_eval_baseline.json) and fails on:
  - a regression: a case that passed in the baseline now fails (majority of runs);
  - newly invented numbers: a case whose answers now contain numbers missing from its sources, where the
    baseline had none;
  - a changed rule: a value in ircc_rules.yaml that a case depends on (its rules_keys) differs from the
    baseline. Re-check those cases by hand, then refresh the baseline;
  - a failing case whose pages changed since the baseline (kb_version: the case's page_versions differ from the
    run's snapshot). It is not called a regression, since the page may now say something else, but the gate can't
    pass it either: compare main and the change on today's pages, or re-check the case by hand;
  - a run during which pages changed (kb_changed_during_run): its cases ran on mixed text.

Changed pages, compared on today's pages: when a failing case's pages changed since the baseline, the gate runs
the same cases with origin/main's code (--compare-ref, a temporary git worktree) on the same pages, 3 runs each:
  - main passes, this code fails      -> a REGRESSION after all (the code, not the page);
  - main fails too                    -> not the code: the page now says something else, and the case's expected
                                         answer may be out of date. Reported for the owner to re-check; it does
                                         not fail the gate;
  - the pages differ between the runs, or the checkout is main itself -> still CAN'T JUDGE (fails).
Improvements and new cases are reported but never fail the gate.

Model builds (M0.11): the quick gate fails at once if a configured model's build differs from its pin in
app/data/model_pins.yaml, since a few critical cases can't vouch for a new build. --full still runs (that is
how a new build is evaluated) and says so; after reviewing it, update the baseline and run
scripts/pin_models.py --accept.

Ollama is not perfectly repeatable even at temperature 0, so in quick mode a baseline-passing case that fails
is re-run twice more and judged by majority of 3 before it counts as a regression.

Usage (from backend/):
  .venv\\Scripts\\python.exe scripts\\eval_gate.py                    # quick: critical cases, 1 run (+ re-checks)
  .venv\\Scripts\\python.exe scripts\\eval_gate.py --full             # all cases, 3 runs each (logs\\eval_gate_full_<stamp>.json)
  .venv\\Scripts\\python.exe scripts\\eval_gate.py --system-prompt-file broken.txt   # gate a prompt variant
  .venv\\Scripts\\python.exe scripts\\eval_gate.py --update-baseline logs\\eval_full.json   # after a reviewed full run
"""

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

import yaml  # noqa: E402

import eval_rag  # noqa: E402

REPO = BACKEND.parent
BASELINE = BACKEND / "tests" / "data" / "rag_eval_baseline.json"
RULES_FILE = BACKEND / "app" / "data" / "ircc_rules.yaml"


def rule_values(keys: List[str]) -> Dict[str, Any]:
    rules = yaml.safe_load(RULES_FILE.read_text(encoding="utf-8"))
    values = {}
    for key in keys:
        node: Any = rules
        for part in key.split("."):
            node = node.get(part) if isinstance(node, dict) else None
        values[key] = json.loads(json.dumps(node, default=str))
    return values


def _ungrounded_majority(result: dict) -> bool:
    runs = result["run_results"]
    return sum(bool(r["ungrounded_numbers"]) for r in runs) * 2 > len(runs)


async def _versions(model: str) -> Dict[str, Any]:
    from app.services.llm import llm_service
    from app.services.rule_engine import get_rules_content_hash
    from app.services.tracing import _prompt_version

    digest = await llm_service.model_digest(model)
    await llm_service.close()
    return {"model": model, "model_digest": digest, "prompt_version": _prompt_version(),
            "rules_version": get_rules_content_hash()}


def pin_gate_problem(pin_report, full: bool) -> str:
    """Why the gate can't judge these model builds ('' if it can). Quick runs need pinned builds."""
    if pin_report.ok:
        return ""
    problems = "; ".join(pin_report.problems())
    if full:
        return f"note: model builds differ from their pins ({problems}). This full run evaluates the new builds."
    return (f"FAIL: model builds differ from their pins ({problems}). The quick gate can't judge a new build: run "
            "--full, review it, refresh the baseline, then scripts/pin_models.py --accept.")


def build_baseline(report: dict, versions: dict) -> dict:
    results = report["results"]
    if report["summary"]["runs"] < 3:
        raise SystemExit("A baseline needs a run with --runs 3 or more (Ollama varies between runs).")
    moved = report["summary"].get("kb_changed_during_run")
    if moved:
        raise SystemExit(f"Pages changed during this run ({', '.join(moved)}); it can't be a baseline.")
    cases = json.loads(eval_rag.EVAL_SET.read_text(encoding="utf-8"))["cases"]
    if len(results) != len(cases):
        raise SystemExit(f"A baseline needs the full set ({len(cases)} cases); this report has {len(results)}.")
    return {
        "created": date.today().isoformat(), **versions,
        "kb_version": report["summary"].get("kb_version"),
        # the gate replays this mode: a verified-path baseline compared with fast-path runs would be meaningless
        "agent_mode": report["summary"].get("agent_mode", "shadow"),
        "eval_set_version": report["summary"].get("eval_set_version"), "runs": report["summary"]["runs"],
        "summary": report["summary"],
        "cases": {r["id"]: {"type": r["type"], "critical": r["critical"], "passed": r["passed"], "passes": r["passes"],
                            "runs": r["runs"], "ungrounded": _ungrounded_majority(r),
                            "rules_values": rule_values(r.get("rules_keys", [])),
                            "page_versions": r.get("page_versions", {})} for r in results},
    }


def accept_cases(baseline: dict, report: dict, versions: dict, today: str) -> List[str]:
    """
    Record fixed cases as passing in the baseline without a full re-run. Only cases that passed by majority in a
    report with 3+ runs are accepted; each acceptance is logged in baseline["history"]. Returns the accepted ids.
    """
    if report["summary"]["runs"] < 3:
        raise SystemExit("Accepting cases needs a report with --runs 3 or more.")
    accepted = []
    for r in report["results"]:
        if r["id"] not in baseline["cases"]:
            raise SystemExit(f"{r['id']} is not in the baseline; refresh the full baseline to add new cases.")
        if not r["passed"]:
            raise SystemExit(f"{r['id']} did not pass by majority ({r['passes']}/{r['runs']}); not accepted.")
        baseline["cases"][r["id"]].update(passed=True, passes=r["passes"], runs=r["runs"],
                                          ungrounded=_ungrounded_majority(r),
                                          rules_values=rule_values(r.get("rules_keys", [])),
                                          page_versions=r.get("page_versions", {}))
        accepted.append(r["id"])
    baseline["summary"]["passed"] = sum(c["passed"] for c in baseline["cases"].values())
    baseline.setdefault("history", []).append({"date": today, "accepted": accepted, **versions})
    for key in ("model_digest", "prompt_version", "rules_version"):
        baseline[key] = versions[key]
    return accepted


def changed_pages(base: dict, result: dict, snapshot: Optional[Dict[str, str]]) -> List[str]:
    """The pages this case read in the baseline whose version differs now. With the run's snapshot every baseline
    page is checked; without one (an older report) only the pages the case read again."""
    now = snapshot if snapshot is not None else result.get("page_versions", {})
    return sorted(url for url, version in (base.get("page_versions") or {}).items()
                  if (url in now or snapshot is not None) and now.get(url, "missing") != version)


def case_ids(items: List[str]) -> List[str]:
    """The ids in finding lines such as "distractor_40_hours (0/3 passed)"."""
    return [item.split(" ", 1)[0] for item in items]


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO), *args], check=True, capture_output=True, text=True).stdout.strip()


def run_ref_on(ref: str, ids: List[str], baseline: dict, out: Path) -> Optional[dict]:
    """These cases with `ref`'s code on today's pages (3 runs each), or None when this checkout is `ref` itself.
    The code comes from a temporary git worktree; it runs with this checkout's venv and from this backend/ folder,
    so the settings (.env), the vector store and the database are the live ones, and nothing is copied."""
    if "/" in ref:  # a remote branch: compare with what was merged, not a stale local copy of it
        remote, branch = ref.split("/", 1)
        try:
            _git("fetch", remote, branch)
        except subprocess.CalledProcessError as e:
            print(f"  note: could not fetch {ref} ({(e.stderr or '').strip()[:120]}); using the local copy", flush=True)
    ref_sha, head = _git("rev-parse", ref), _git("rev-parse", "HEAD")
    if ref_sha == head:
        return None
    tmp = Path(tempfile.mkdtemp(prefix="pendu_gate_"))
    tree = tmp / "ref"
    _git("worktree", "add", "--detach", str(tree), ref_sha)
    try:
        subprocess.run([sys.executable, str(tree / "backend" / "scripts" / "eval_rag.py"),
                        "--models", baseline["model"], "--agent-mode", baseline.get("agent_mode", "shadow"),
                        "--only", ",".join(ids), "--runs", "3", "--out", str(out)], cwd=BACKEND, check=True)
        report = json.loads(out.read_text(encoding="utf-8"))
        report["ref"] = {"name": ref, "sha": ref_sha}
        out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        return report
    finally:
        try:
            _git("worktree", "remove", "--force", str(tree))
        except subprocess.CalledProcessError:
            _git("worktree", "prune")
        shutil.rmtree(tmp, ignore_errors=True)


def judge_on_todays_pages(ids: List[str], ref_report: dict, kb_version: Optional[str]) -> Dict[str, List[str]]:
    """Failing cases whose pages changed, judged against the reference code run on the same pages."""
    out: Dict[str, List[str]] = {"regressions": [], "outdated_expectations": [], "cant_judge": []}
    ref = ref_report.get("ref", {}).get("name", "main")
    if not kb_version or ref_report["summary"].get("kb_version") != kb_version:
        out["cant_judge"] = [f"{i} (the pages differ between this run and {ref}'s)" for i in ids]
        return out
    by_id = {r["id"]: r for r in ref_report["results"]}
    for case_id in ids:
        r = by_id.get(case_id)
        if r is None:
            out["cant_judge"].append(f"{case_id} (not in {ref}'s eval set)")
        elif r["passed"]:
            out["regressions"].append(f"{case_id} ({ref} passes on today's pages, {r['passes']}/{r['runs']})")
        else:
            out["outdated_expectations"].append(
                f"{case_id} ({ref} fails too on today's pages, {r['passes']}/{r['runs']}): re-check the expected "
                "answer against the page")
    return out


def compare(baseline: dict, results: List[dict], snapshot: Optional[Dict[str, str]] = None) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {"regressions": [], "changed_page_failures": [], "new_ungrounded": [],
                                 "rule_changes": [], "page_changes": [], "improvements": [], "new_cases": [],
                                 "unstable": []}
    for r in results:
        base = baseline["cases"].get(r["id"])
        if base is None:
            out["new_cases"].append(r["id"])
            continue
        changed = [k for k, v in rule_values(r.get("rules_keys", [])).items() if base["rules_values"].get(k) != v]
        if changed:
            out["rule_changes"].append(f"{r['id']} ({', '.join(changed)})")
        pages = changed_pages(base, r, snapshot)
        if pages:
            out["page_changes"].append(f"{r['id']} ({', '.join(pages)})")
        if base["passed"] and not r["passed"]:
            key = "changed_page_failures" if pages else "regressions"
            out[key].append(f"{r['id']} ({r['passes']}/{r['runs']} passed)")
        elif not base["passed"] and r["passed"]:
            out["improvements"].append(r["id"])
        if not base["ungrounded"] and _ungrounded_majority(r):
            numbers = sorted({n for run in r["run_results"] for n in run["ungrounded_numbers"]})
            out["new_ungrounded"].append(f"{r['id']} {numbers}")
        if not r["stable"]:
            out["unstable"].append(r["id"])
    return out


async def run_gate(args) -> int:
    if args.accept:
        if not BASELINE.exists():
            print("FAIL: no baseline to update.")
            return 1
        baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
        report = json.loads(Path(args.accept).read_text(encoding="utf-8"))
        accepted = accept_cases(baseline, report, await _versions(baseline["model"]), date.today().isoformat())
        BASELINE.write_text(json.dumps(baseline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Accepted as passing: {', '.join(accepted)} -> baseline now {baseline['summary']['passed']}/{len(baseline['cases'])}")
        return 0

    if args.update_baseline:
        report = json.loads(Path(args.update_baseline).read_text(encoding="utf-8"))
        baseline = build_baseline(report, await _versions(report["summary"]["model"]))
        if BASELINE.exists():  # relabels and acceptances stay on record
            baseline["history"] = json.loads(BASELINE.read_text(encoding="utf-8")).get("history", [])
        baseline.setdefault("history", []).append({"date": baseline["created"], "baseline": "rebuilt",
                                                   "agent_mode": baseline["agent_mode"],
                                                   "passed": baseline["summary"]["passed"]})
        BASELINE.write_text(json.dumps(baseline, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        s = baseline["summary"]
        print(f"Baseline written: {s['passed']}/{s['cases']} cases pass ({s['runs']} runs) -> {BASELINE}")
        return 0

    if not BASELINE.exists():
        print("FAIL: no baseline yet. Run a full evaluation (--runs 3) and --update-baseline it.")
        return 1
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))

    from app.services.model_pins import check_pins
    pins = await check_pins()
    pin_problem = pin_gate_problem(pins, args.full)
    if pin_problem:
        print(pin_problem)
        if not args.full:
            return 1

    # A full run takes hours: give it its own file so the next quick run (eval_gate_last.json) can't overwrite it
    out = BACKEND / "logs" / (f"eval_gate_full_{datetime.now():%Y%m%d_%H%M}.json" if args.full else "eval_gate_last.json")
    argv = ["--models", baseline["model"], "--out", str(out),
            "--agent-mode", baseline.get("agent_mode", "shadow")]
    argv += ["--runs", "3"] if args.full else ["--critical", "--runs", "1"]
    if args.system_prompt_file:
        argv += ["--system-prompt-file", args.system_prompt_file]
    report = (await eval_rag.main(argv))[0]
    results = report["results"]

    if not args.full:
        # Re-check baseline-passing cases that failed once: judge them by majority of 3 before calling a regression
        suspects = [r["id"] for r in results if not r["passed"] and baseline["cases"].get(r["id"], {}).get("passed")]
        if suspects:
            print(f"\nRe-checking {len(suspects)} case(s) that failed once: {', '.join(suspects)}")
            recheck_argv = ["--models", baseline["model"], "--only", ",".join(suspects), "--runs", "2",
                            "--out", str(BACKEND / "logs" / "eval_gate_recheck.json")]
            if args.system_prompt_file:
                recheck_argv += ["--system-prompt-file", args.system_prompt_file]
            rechecked = {r["id"]: r for r in (await eval_rag.main(recheck_argv))[0]["results"]}
            for r in results:
                if r["id"] in rechecked:
                    runs = r["run_results"] + rechecked[r["id"]]["run_results"]
                    passes = sum(x["passed"] for x in runs)
                    r.update(run_results=runs, runs=len(runs), passes=passes, passed=passes * 2 > len(runs),
                             stable=passes in (0, len(runs)))

    findings = compare(baseline, results, report.get("kb_snapshot"))
    versions = await _versions(baseline["model"])
    moved = report["summary"].get("kb_changed_during_run") or []
    findings["outdated_expectations"] = []
    if findings["changed_page_failures"] and not moved and args.compare_ref:
        ids = case_ids(findings["changed_page_failures"])
        print(f"\n{len(ids)} failing case(s) read pages that changed since the baseline: running {args.compare_ref} "
              f"on them, on today's pages ({', '.join(ids)})", flush=True)
        ref_report = run_ref_on(args.compare_ref, ids, baseline, BACKEND / "logs" / "eval_gate_ref.json")
        if ref_report is None:
            print(f"  this checkout is {args.compare_ref} itself: nothing to compare with", flush=True)
        else:
            verdict = judge_on_todays_pages(ids, ref_report, report["summary"].get("kb_version"))
            findings["regressions"] += verdict["regressions"]
            findings["outdated_expectations"] = verdict["outdated_expectations"]
            findings["changed_page_failures"] = verdict["cant_judge"]
    failed = bool(findings["regressions"] or findings["changed_page_failures"] or findings["new_ungrounded"]
                  or findings["rule_changes"] or moved)

    print("\n" + "=" * 72)
    print(f"Eval gate ({'full' if args.full else 'quick'}): {sum(r['passed'] for r in results)}/{len(results)} cases pass "
          f"| baseline {baseline['created']}: {baseline['summary']['passed']}/{baseline['summary']['cases']}")
    for url in moved:
        print(f"  RUN INVALID: this page changed during the run: {url}")
    for key, label in (("regressions", "REGRESSION"),
                       ("changed_page_failures", "CAN'T JUDGE - fails, but its pages changed since the baseline; "
                                                 "compare with main on today's pages or re-check by hand"),
                       ("outdated_expectations", "PAGE CHANGED, EXPECTED ANSWER TO RE-CHECK (not the code)"),
                       ("new_ungrounded", "NEW INVENTED NUMBERS"),
                       ("rule_changes", "RULE CHANGED - re-check, then refresh the baseline"),
                       ("page_changes", "page changed since the baseline"),
                       ("improvements", "improved"), ("new_cases", "new case (not gated until the baseline is refreshed)"),
                       ("unstable", "unstable across runs")):
        for item in findings[key]:
            print(f"  {label}: {item}")
    for key in ("model_digest", "prompt_version", "rules_version"):
        if versions[key] != baseline.get(key):
            print(f"  note: {key} changed since the baseline ({baseline.get(key)} -> {versions[key]})")
    kb_now = report["summary"].get("kb_version")
    if not baseline.get("kb_version"):
        print("  note: the baseline has no page versions (made before 2026-11-29): a changed page shows as a "
              "regression; refresh the baseline")
    elif kb_now != baseline["kb_version"]:
        print(f"  note: the knowledge base changed since the baseline ({baseline['kb_version']} -> {kb_now})")
    if pin_problem:
        print("  note: evaluated on unpinned model builds; if this run is acceptable, refresh the baseline and run "
              "scripts/pin_models.py --accept")
    print(f"Report: {out}")
    print(f"RESULT: {'FAIL' if failed else 'PASS'}")
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="all cases, 3 runs each (slow)")
    ap.add_argument("--system-prompt-file", default="")
    ap.add_argument("--compare-ref", default="origin/main",
                    help="code to run on today's pages when a failing case's pages changed ('' to skip)")
    ap.add_argument("--update-baseline", default="", help="write the baseline from this full-run report")
    ap.add_argument("--accept", default="", help="mark the (fixed) cases in this 3+ run report as passing in the baseline")
    return asyncio.run(run_gate(ap.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
