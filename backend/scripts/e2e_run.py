"""
End-to-end run: the real frontend and backend together in a browser, with a stand-in model.

    python scripts/e2e_run.py                 # build the frontend, run every flow, stop everything
    python scripts/e2e_run.py --skip-build    # reuse frontend/.next from an earlier build
    python scripts/e2e_run.py -k chat         # only flows whose name matches
    python scripts/e2e_run.py --headed        # watch the browser
    python scripts/e2e_run.py --keep-running  # leave everything up afterwards, to debug by hand

What runs: e2e/fake_ollama.py (instead of Ollama), the API (uvicorn), one Celery worker for every queue, and the
built frontend (`next start`). They use their own PostgreSQL database (visa_chatbot_e2e, dropped and recreated
empty, migrated with Alembic), their own Redis databases (13-15, flushed) and their own Chroma folder, so nothing in
development data is read or written. The ports must be free: 8000 (the frontend proxies /api/v1 there), 3100, 11555.

Debugging: everything lands in backend/e2e_artifacts/ (recreated each run):
  logs/<process>.log     each process's output       fake_ollama.jsonl   every model request and reply
  tests/<test>/          on failure: trace.zip (open with `playwright show-trace`), screenshot, page HTML,
                         console messages and failed requests
  junit.xml              results per test
On failure the last lines of every log are printed here too, so a CI run shows the cause without downloading.
"""

import argparse
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parents[1]
FRONTEND = BACKEND.parent / "frontend"
ARTIFACTS = BACKEND / "e2e_artifacts"
E2E_DATABASE = "visa_chatbot_e2e"
PORTS = {"api": 8000, "frontend": 3100, "ollama": 11555}
REDIS_DBS = (13, 14, 15)  # app, Celery broker, Celery results
WINDOWS = os.name == "nt"


def say(message: str) -> None:
    print(f"[e2e {time.strftime('%H:%M:%S')}] {message}", flush=True)


def masked(url: str) -> str:
    parts = urlsplit(url)
    if parts.password:
        netloc = parts.netloc.replace(f":{parts.password}@", ":***@")
        return urlunsplit(parts._replace(netloc=netloc))
    return url


def with_database(url: str, name: str) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{name}"))


def with_redis_db(url: str, index: int) -> str:
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path=f"/{index}"))


def port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


class Processes:
    """Child processes, each logging to its own file; all stopped (with their children) on exit."""

    def __init__(self, logs: Path):
        self.logs = logs
        self.running: list = []

    def start(self, name: str, args: list, cwd: Path, env: dict) -> subprocess.Popen:
        log = open(self.logs / f"{name}.log", "w", encoding="utf-8", errors="replace")
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if WINDOWS else 0
        process = subprocess.Popen(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=flags, start_new_session=not WINDOWS)
        self.running.append((name, process, log))
        say(f"started {name} (pid {process.pid})")
        return process

    def check_alive(self) -> None:
        for name, process, _ in self.running:
            if process.poll() is not None:
                raise RuntimeError(f"{name} exited early with code {process.returncode} (see logs/{name}.log)")

    def stop_all(self) -> None:
        for name, process, log in reversed(self.running):
            if process.poll() is None:
                if WINDOWS:  # the whole tree: next start and celery spawn children
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                else:
                    try:
                        os.killpg(process.pid, signal.SIGTERM)
                    except ProcessLookupError:
                        pass
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
            log.close()
        self.running.clear()


def wait_for(what: str, check, timeout: float, processes: Processes) -> None:
    deadline = time.monotonic() + timeout
    last_error = ""
    while time.monotonic() < deadline:
        processes.check_alive()
        try:
            if check():
                say(f"{what}: ready")
                return
        except Exception as e:  # not up yet
            last_error = f"{type(e).__name__}: {e}"
        time.sleep(1)
    raise RuntimeError(f"{what} not ready after {timeout:.0f} s {f'({last_error})' if last_error else ''}")


def http_ok(url: str) -> bool:
    with urllib.request.urlopen(url, timeout=5) as response:
        return response.status == 200


def recreate_database(admin_url: str) -> None:
    import psycopg2

    parts = urlsplit(admin_url.replace("+asyncpg", ""))
    conn = psycopg2.connect(dbname="postgres", user=parts.username, password=parts.password,
                            host=parts.hostname, port=parts.port or 5432)
    conn.autocommit = True
    with conn.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s", (E2E_DATABASE,))
        cur.execute(f'DROP DATABASE IF EXISTS "{E2E_DATABASE}"')
        cur.execute(f'CREATE DATABASE "{E2E_DATABASE}"')
    conn.close()


def flush_redis(redis_url: str) -> None:
    import redis

    for index in REDIS_DBS:
        redis.Redis.from_url(with_redis_db(redis_url, index)).flushdb()


def tail(path: Path, lines: int = 40) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return "(no log)"


def main() -> int:
    parser = argparse.ArgumentParser(description="End-to-end run (see the module docstring).")
    parser.add_argument("--skip-build", action="store_true", help="reuse frontend/.next")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    parser.add_argument("--keep-running", action="store_true", help="leave everything running afterwards")
    parser.add_argument("-k", default="", help="only tests whose name matches (pytest -k)")
    args = parser.parse_args()

    sys.path.insert(0, str(BACKEND))
    from app.core.config import settings  # reads .env locally, the CI env in CI

    base_db = os.getenv("TEST_DATABASE_URL") or settings.DATABASE_URL
    database_url = with_database(base_db, E2E_DATABASE)
    redis_url = settings.REDIS_URL

    shutil.rmtree(ARTIFACTS, ignore_errors=True)
    logs = ARTIFACTS / "logs"
    logs.mkdir(parents=True)
    (ARTIFACTS / "tests").mkdir()
    chroma = ARTIFACTS / "chroma"

    busy = [f"{name} ({port})" for name, port in PORTS.items() if not port_free(port)]
    if busy:
        say(f"ports in use: {', '.join(busy)}. Stop the dev servers first; the e2e run won't share them.")
        return 2

    env = {
        **os.environ,
        "DATABASE_URL": database_url,
        "TEST_DATABASE_URL": database_url,
        "ALEMBIC_DATABASE_URL": database_url,
        "DATABASE_AUTO_CREATE_TABLES": "0",
        "ENVIRONMENT": "testing",
        "SECRET_KEY": secrets.token_urlsafe(48),
        "REDIS_URL": with_redis_db(redis_url, REDIS_DBS[0]),
        "CELERY_BROKER_URL": with_redis_db(redis_url, REDIS_DBS[1]),
        "CELERY_RESULT_BACKEND": with_redis_db(redis_url, REDIS_DBS[2]),
        "CHROMA_PERSIST_DIRECTORY": str(chroma),
        "OLLAMA_BASE_URL": f"http://127.0.0.1:{PORTS['ollama']}",
        "PYTHONPATH": str(BACKEND),
        "PYTHONUNBUFFERED": "1",
        "NEXT_TELEMETRY_DISABLED": "1",
        "NODE_OPTIONS": "--dns-result-order=ipv4first",  # the frontend proxies to "localhost"; the API is on IPv4
    }
    python = sys.executable
    processes = Processes(logs)
    failed_step = None
    exit_code = 1
    try:
        failed_step = "database"
        say(f"database: recreating {masked(database_url)}")
        recreate_database(database_url)
        subprocess.run([python, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True,
                       stdout=open(logs / "alembic.log", "w"), stderr=subprocess.STDOUT)
        say("database: migrated")

        failed_step = "redis"
        flush_redis(redis_url)
        say(f"redis: databases {REDIS_DBS} flushed")

        failed_step = "fake ollama"
        processes.start("fake_ollama", [python, "e2e/fake_ollama.py", "--port", str(PORTS["ollama"]),
                                        "--log", str(ARTIFACTS / "fake_ollama.jsonl")], BACKEND, env)
        wait_for("fake ollama", lambda: http_ok(f"http://127.0.0.1:{PORTS['ollama']}/api/tags"), 30, processes)

        failed_step = "seed"
        subprocess.run([python, "e2e/seed.py"], cwd=BACKEND, env=env, check=True,
                       stdout=open(logs / "seed.log", "w"), stderr=subprocess.STDOUT)
        say("seed: " + " | ".join(line for line in (logs / "seed.log").read_text().splitlines() if line.startswith("seeded")))

        failed_step = "api and worker"
        processes.start("api", [python, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1",
                                "--port", str(PORTS["api"])], BACKEND, env)
        processes.start("worker", [python, "-m", "celery", "-A", "app.workers.celery_app", "worker", "--pool=solo",
                                   "--queues=default,answers,verified,ingestion,changes,crawler",
                                   "--hostname=e2e@%h", "--loglevel=INFO"], BACKEND, env)

        failed_step = "frontend build"
        node = shutil.which("node") or "node"
        next_bin = str(FRONTEND / "node_modules" / "next" / "dist" / "bin" / "next")
        if not args.skip_build:
            say("frontend: building (next build)")
            subprocess.run([node, next_bin, "build"], cwd=FRONTEND, env=env, check=True,
                           stdout=open(logs / "frontend_build.log", "w"), stderr=subprocess.STDOUT)
        failed_step = "frontend"
        processes.start("frontend", [node, next_bin, "start", "-p", str(PORTS["frontend"])], FRONTEND, env)

        failed_step = "readiness"
        api = f"http://127.0.0.1:{PORTS['api']}/api/v1/health"
        wait_for("api", lambda: http_ok(api) and http_ok(api + "/db") and http_ok(api + "/redis"), 90, processes)
        wait_for("worker", lambda: "ready" in (logs / "worker.log").read_text(errors="replace"), 90, processes)
        wait_for("frontend", lambda: http_ok(f"http://127.0.0.1:{PORTS['frontend']}/login"), 90, processes)

        failed_step = "tests"
        test_env = {**env, "E2E_BASE_URL": f"http://localhost:{PORTS['frontend']}",
                    "E2E_ARTIFACTS": str(ARTIFACTS / "tests"), "E2E_HEADED": "1" if args.headed else ""}
        command = [python, "-m", "pytest", "e2e", "-c", "e2e/pytest.ini", "-v", "-p", "no:cacheprovider",
                   f"--junitxml={ARTIFACTS / 'junit.xml'}"] + (["-k", args.k] if args.k else [])
        say("tests: " + " ".join(command[2:]))
        exit_code = subprocess.run(command, cwd=BACKEND, env=test_env).returncode
        failed_step = None if exit_code == 0 else "tests"
    except KeyboardInterrupt:
        say("interrupted")
    except Exception as e:
        say(f"FAILED at {failed_step}: {e}")
    finally:
        if failed_step:
            for log in sorted(logs.glob("*.log")):
                print(f"\n----- last lines of logs/{log.name} -----\n{tail(log)}", flush=True)
        if args.keep_running and failed_step != "database":
            say(f"left running (Ctrl+C to stop): http://localhost:{PORTS['frontend']}")
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                pass
        processes.stop_all()
        say(f"artifacts: {ARTIFACTS}")
    if failed_step and exit_code == 0:
        exit_code = 1
    say("PASSED" if exit_code == 0 else f"FAILED ({failed_step})")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
