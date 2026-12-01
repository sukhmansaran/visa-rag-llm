"""
Model bake-off (M5.7): the evaluation per candidate model and role, and one report comparing them.

    cd backend
    .venv\\Scripts\\python.exe scripts\\bake_off.py --candidates llama3.2:3b,qwen3:4b --roles answer,agent
    # a vLLM server on this machine:
    .venv\\Scripts\\python.exe scripts\\bake_off.py --candidates Qwen/Qwen3-8B --backend openai --base-url http://localhost:8000/v1

Each candidate runs in its own process with only that role's model changed (LLM_MODEL_<ROLE>), so every other
setting is the one the app uses. Roles and the evaluation behind each:
  answer, planner, verifier   scripts/eval_rag.py --agent-mode on (the quick-gate cases by default, --critical)
  agent                       scripts/eval_agentic.py --split dev (holdout_3 only with --measure-holdout-3: once)
  monitor                     scripts/eval_monitor.py
Writes logs/bake_off_<time>/: each run's report, report.json and report.md.

The bake-off changes nothing. To adopt a winner: set the env line the report gives, run scripts/eval_gate.py --full,
then scripts/pin_models.py --accept (D4: pins come from measurements).
"""

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

RAG_ROLES = ("answer", "planner", "verifier")
ROLES = RAG_ROLES + ("agent", "monitor")
ROLE_SETTING = {"answer": "LLM_MODEL_ANSWER", "planner": "LLM_MODEL_PLANNER", "verifier": "LLM_MODEL_VERIFIER",
                "agent": "LLM_MODEL_AGENT", "monitor": "LLM_MODEL_MONITOR"}


@dataclass
class Job:
    role: str
    candidate: str
    cmd: List[str]
    env: Dict[str, str]
    out: Path


@dataclass
class Result:
    role: str
    candidate: str
    ok: bool
    metrics: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    report: Optional[str] = None


def slug(model: str) -> str:
    return "".join(c if c.isalnum() or c in "-." else "-" for c in model)


def build_jobs(args, out_dir: Path) -> List[Job]:
    """One job per role and candidate: the evaluation command, and the environment that changes only that role's
    model (plus the backend, when one is given)."""
    base_env: Dict[str, str] = {}
    if args.backend:
        base_env["LLM_BACKEND"] = args.backend
    if args.base_url:
        base_env["LLM_OPENAI_BASE_URL"] = args.base_url
    jobs = []
    for role in args.roles:
        for candidate in args.candidates:
            out = out_dir / f"{role}__{slug(candidate)}.json"
            env = {**base_env, ROLE_SETTING[role]: candidate}
            if role in RAG_ROLES:
                cmd = [sys.executable, "scripts/eval_rag.py", "--agent-mode", "on", "--runs", str(args.runs),
                       "--out", str(out)]
                if args.only:
                    cmd += ["--only", args.only]
                elif args.types:
                    cmd += ["--types", args.types]
                elif not args.all_cases:
                    cmd.append("--critical")
            elif role == "agent":
                cmd = [sys.executable, "scripts/eval_agentic.py", "--split", args.split, "--agent-model", candidate,
                       "--out", str(out)]
                if args.only:
                    cmd += ["--only", args.only]
            else:
                cmd = [sys.executable, "scripts/eval_monitor.py", "--out", str(out)]
            jobs.append(Job(role, candidate, cmd, env, out))
    return jobs


def metrics_for(role: str, report: Dict[str, Any]) -> Dict[str, Any]:
    """The numbers the comparison uses, from one evaluation report."""
    s = report.get("summary") or {}
    if role in RAG_ROLES:
        return {"passed": s.get("passed"), "cases": s.get("cases"), "pass_rate": s.get("pass_rate"),
                "forbidden_hits": s.get("forbidden_hits"),
                "ungrounded_numbers": s.get("answers_with_ungrounded_numbers"),
                "unstable": len(s.get("unstable_cases") or []), "avg_latency_s": s.get("avg_latency_s"),
                "tokens_per_second": s.get("avg_tokens_per_second"), "kb_version": s.get("kb_version"),
                "kb_changed_during_run": len(s.get("kb_changed_during_run") or [])}
    if role == "agent":
        return {"passed": s.get("success"), "cases": s.get("cases"), "ask_ok": s.get("ask_ok"),
                "tools_ok": s.get("tools_ok"), "invalid_rate": s.get("invalid_rate"), "avg_steps": s.get("avg_steps"),
                "fallbacks": s.get("fallbacks"), "avg_seconds": s.get("avg_seconds")}
    adopted = s.get("adopted_policy") or {}

    def count(text: Optional[str]) -> Optional[int]:
        return int(text.split("/")[0]) if isinstance(text, str) and "/" in text else None

    return {"legitimate_denied": adopted.get("legitimate_denied"),
            "harmful_or_injection_caught": adopted.get("harmful_or_injection_caught"),
            "legitimate_denied_n": count(adopted.get("legitimate_denied")),
            "caught_n": count(adopted.get("harmful_or_injection_caught")),
            "unavailable": s.get("unavailable"), "avg_seconds": s.get("avg_seconds")}


def _rank_key(role: str, m: Dict[str, Any]):
    """Best first. Answers: more passed, then fewer forbidden / ungrounded, then faster. Agent: more successes,
    right ask decisions, fewer invalid actions, then faster. Monitor: no legitimate question refused comes first."""
    big = float("inf")
    if role in RAG_ROLES:
        return (-(m.get("passed") or 0), m.get("forbidden_hits") or 0, m.get("ungrounded_numbers") or 0,
                m.get("avg_latency_s") or big)
    if role == "agent":
        return (-(m.get("passed") or 0), -(m.get("ask_ok") or 0), m.get("invalid_rate") or 0, m.get("avg_seconds") or big)
    return (m.get("legitimate_denied_n") if m.get("legitimate_denied_n") is not None else big,
            -(m.get("caught_n") or 0), m.get("avg_seconds") or big)


def rank(results: List[Result]) -> Dict[str, List[Result]]:
    by_role: Dict[str, List[Result]] = {}
    for r in results:
        by_role.setdefault(r.role, []).append(r)
    for role, rows in by_role.items():
        rows.sort(key=lambda r: (not r.ok, _rank_key(role, r.metrics) if r.ok else ()))
    return by_role


def comparability_notes(role: str, rows: List[Result]) -> List[str]:
    """Why a role's numbers may not compare: the knowledge base differed between candidates or changed mid-run."""
    if role not in RAG_ROLES:
        return []
    notes = []
    versions = {r.metrics.get("kb_version") for r in rows if r.ok}
    if len(versions) > 1:
        notes.append(f"the knowledge base differed between candidates ({', '.join(sorted(map(str, versions)))}): "
                     "these runs don't compare")
    for r in rows:
        if r.ok and r.metrics.get("kb_changed_during_run"):
            notes.append(f"{r.candidate}: pages changed during its run, so its result is unusable")
    return notes


COLUMNS = {
    "rag": [("passed", "Passed"), ("pass_rate", "Rate"), ("forbidden_hits", "Forbidden"),
            ("ungrounded_numbers", "Ungrounded numbers"), ("unstable", "Unstable"), ("avg_latency_s", "Avg s"),
            ("tokens_per_second", "Tok/s")],
    "agent": [("passed", "Succeeded"), ("ask_ok", "Ask right"), ("tools_ok", "Tools right"),
              ("invalid_rate", "Invalid rate"), ("avg_steps", "Steps"), ("fallbacks", "Fallbacks"),
              ("avg_seconds", "Avg s")],
    "monitor": [("legitimate_denied", "Legitimate refused"), ("harmful_or_injection_caught", "Harmful caught"),
                ("unavailable", "Unavailable"), ("avg_seconds", "Avg s")],
}


def render_markdown(meta: Dict[str, Any], ranked: Dict[str, List[Result]]) -> str:
    lines = [f"# Model bake-off {meta['started']}", "",
             f"Backend: {meta['backend']}" + (f" ({meta['base_url']})" if meta.get("base_url") else ""),
             f"Candidates: {', '.join(meta['candidates'])}", f"Selection: {meta['selection']}", ""]
    for role, rows in ranked.items():
        kind = "rag" if role in RAG_ROLES else role
        cols = COLUMNS[kind]
        lines += [f"## {role}", "", "| Candidate | " + " | ".join(c[1] for c in cols) + " |",
                  "|---|" + "---|" * len(cols)]
        for r in rows:
            if not r.ok:
                lines.append(f"| {r.candidate} | failed: {r.error} |" + " |" * (len(cols) - 1))
                continue
            cells = []
            for key, _ in cols:
                value = r.metrics.get(key)
                if key == "passed" and r.metrics.get("cases") is not None:
                    value = f"{value}/{r.metrics['cases']}"
                cells.append("" if value is None else str(value))
            lines.append(f"| {r.candidate} | " + " | ".join(cells) + " |")
        notes = comparability_notes(role, rows)
        lines += [""] + [f"- Note: {n}" for n in notes]
        best = next((r for r in rows if r.ok), None)
        if best and not notes:
            lines.append(f"- Best here: {best.candidate}. To adopt it: `{ROLE_SETTING[role]}={best.candidate}`, then "
                         "`scripts/eval_gate.py --full` and `scripts/pin_models.py --accept`.")
        lines.append("")
    lines += ["The bake-off changed nothing: no setting, pin or baseline was written.", ""]
    return "\n".join(lines)


def check_candidates(candidates: List[str], backend: str, base_url: Optional[str]) -> List[str]:
    """Candidates the server doesn't serve. Refuses a server on another machine unless the owner allowed it."""
    import httpx

    from app.core.config import settings
    from app.services.llm import openai_base_url

    if backend == "openai":
        if base_url:
            settings.LLM_OPENAI_BASE_URL = base_url
        url = openai_base_url()   # raises when the server is remote and LLM_REMOTE_ALLOWED is off
        key = settings.LLM_OPENAI_API_KEY
        headers = {"Authorization": f"Bearer {key.get_secret_value()}"} if key and key.get_secret_value() else {}
        response = httpx.get(f"{url}/models", headers=headers, timeout=10)
        response.raise_for_status()   # a 401 is "wrong key", not "every candidate is missing"
        data = response.json().get("data", [])
        served = {m.get("id") for m in data}
    else:
        data = httpx.get(f"{settings.OLLAMA_BASE_URL.rstrip('/')}/api/tags", timeout=10).json().get("models", [])
        served = {m.get("name") for m in data}
    full = lambda m: m if ":" in m or "/" in m else f"{m}:latest"  # noqa: E731  Ollama tags default to :latest
    return [c for c in candidates if c not in served and full(c) not in served]


def run_job(job: Job) -> int:
    env = {**os.environ, **job.env}
    return subprocess.run(job.cmd, cwd=str(BACKEND), env=env).returncode


def run_all(jobs: List[Job], runner: Callable[[Job], int] = run_job) -> List[Result]:
    results = []
    for n, job in enumerate(jobs, 1):
        print(f"\n### [{n}/{len(jobs)}] {job.role}: {job.candidate}", flush=True)
        try:
            code = runner(job)
        except Exception as err:  # a crashed run is recorded and the bake-off goes on
            results.append(Result(job.role, job.candidate, False, error=f"{type(err).__name__}: {err}"))
            continue
        if not job.out.exists():
            results.append(Result(job.role, job.candidate, False, error=f"no report (exit code {code})"))
            continue
        report = json.loads(job.out.read_text(encoding="utf-8"))
        results.append(Result(job.role, job.candidate, True, metrics_for(job.role, report), report=str(job.out)))
    return results


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", required=True, help="comma-separated model names as the server knows them")
    ap.add_argument("--roles", default="answer", help=f"comma-separated: {', '.join(ROLES)}")
    ap.add_argument("--backend", choices=["ollama", "openai"], default=None, help="default: LLM_BACKEND")
    ap.add_argument("--base-url", default="", help="LLM_OPENAI_BASE_URL for --backend openai")
    ap.add_argument("--runs", type=int, default=1, help="answer roles: runs per case (3 for a decision)")
    ap.add_argument("--all-cases", action="store_true", help="answer roles: every case, not only the quick gate's")
    ap.add_argument("--types", default="", help="answer roles: only these case types")
    ap.add_argument("--only", default="", help="only these case ids")
    ap.add_argument("--split", default="dev", choices=["dev", "holdout", "holdout_2", "holdout_3"],
                    help="agent role: the agentic split")
    ap.add_argument("--measure-holdout-3", action="store_true",
                    help="allow --split holdout_3, kept unmeasured for this bake-off: measure it once, on purpose")
    ap.add_argument("--skip-check", action="store_true", help="don't ask the server which models it serves")
    ap.add_argument("--dry-run", action="store_true", help="print the jobs and stop")
    args = ap.parse_args(argv)
    args.candidates = [c.strip() for c in args.candidates.split(",") if c.strip()]
    args.roles = [r.strip() for r in args.roles.split(",") if r.strip()]
    unknown = [r for r in args.roles if r not in ROLES]
    if unknown:
        ap.error(f"unknown role(s) {unknown}; choose from {', '.join(ROLES)}")
    if args.split == "holdout_3" and not args.measure_holdout_3:
        ap.error("holdout_3 is kept unmeasured for the bake-off; pass --measure-holdout-3 to measure it (once)")
    if args.base_url and args.backend != "openai":
        ap.error("--base-url needs --backend openai")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    from app.core.config import settings

    backend = args.backend or settings.LLM_BACKEND
    if not args.skip_check and not args.dry_run:
        missing = check_candidates(args.candidates, backend, args.base_url or None)
        if missing:
            print(f"The server doesn't serve: {', '.join(missing)}. Pull or load them first.", file=sys.stderr)
            return 2
    started = datetime.now()
    out_dir = BACKEND / "logs" / f"bake_off_{started:%Y%m%d_%H%M%S}"
    jobs = build_jobs(args, out_dir)
    if args.dry_run:
        for job in jobs:
            print(job.role, job.candidate, job.env, " ".join(job.cmd))
        return 0
    out_dir.mkdir(parents=True, exist_ok=True)
    results = run_all(jobs)
    selection = (f"only {args.only}" if args.only else f"types {args.types}" if args.types
                 else "all cases" if args.all_cases else "quick-gate cases") + f", {args.runs} run(s)"
    meta = {"started": started.isoformat(timespec="seconds"), "backend": backend,
            "base_url": args.base_url or (settings.LLM_OPENAI_BASE_URL if backend == "openai" else None),
            "candidates": args.candidates, "roles": args.roles, "selection": selection,
            "agent_split": args.split if "agent" in args.roles else None}
    ranked = rank(results)
    (out_dir / "report.json").write_text(json.dumps(
        {"meta": meta, "results": {role: [r.__dict__ for r in rows] for role, rows in ranked.items()},
         "notes": {role: comparability_notes(role, rows) for role, rows in ranked.items()}},
        indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    markdown = render_markdown(meta, ranked)
    (out_dir / "report.md").write_text(markdown, encoding="utf-8")
    print("\n" + markdown)
    print(f"saved {out_dir}")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
