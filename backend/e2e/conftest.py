"""
Browser fixtures for the end-to-end flows, with the debugging kept for every failure.

One browser and one signed-in session for the whole run (signed up through the real sign-up page). Each test gets
its own Playwright trace chunk; when a test fails, its folder in E2E_ARTIFACTS gets:
  trace.zip       every action with before/after DOM snapshots, screenshots, network and console
                  (open with: python -m playwright show-trace trace.zip)
  failure.png     the full page at the moment of failure
  page.html       the DOM at the moment of failure
  console.txt     console messages and page errors
  network.txt     requests that failed or answered 4xx/5xx
E2E_TRACE=always keeps the trace for passing tests too.
"""

import os
import re
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import Page, sync_playwright

BASE_URL = os.environ.get("E2E_BASE_URL", "")
ARTIFACTS = Path(os.environ.get("E2E_ARTIFACTS", "e2e_artifacts/tests"))
PASSWORD = "E2e-check-2026"

def pytest_collection_modifyitems(config, items):
    """Without the servers (E2E_BASE_URL unset) every flow is skipped with the reason, not failed."""
    if not BASE_URL:
        skip = pytest.mark.skip(reason="E2E_BASE_URL is not set: run the flows with scripts/e2e_run.py")
        for item in items:
            item.add_marker(skip)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    setattr(item, f"rep_{report.when}", report)


class Recorder:
    """What the page said while one test ran."""

    def __init__(self):
        self.console: list = []
        self.network: list = []

    def attach(self, page: Page) -> None:
        page.on("console", lambda m: self.console.append(f"[{m.type}] {m.text}"))
        page.on("pageerror", lambda e: self.console.append(f"[pageerror] {e}"))
        page.on("requestfailed", lambda r: self.network.append(f"FAILED {r.method} {r.url} ({r.failure})"))
        page.on("response", lambda r: self.network.append(f"{r.status} {r.request.method} {r.url}")
                if r.status >= 400 and "/api/auth/session" not in r.url else None)

    def clear(self) -> None:
        self.console.clear()
        self.network.clear()


@pytest.fixture(scope="session")
def browser_context():
    headed = bool(os.environ.get("E2E_HEADED"))
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not headed, slow_mo=150 if headed else 0)
        context = browser.new_context(base_url=BASE_URL, viewport={"width": 1280, "height": 860})
        context.set_default_timeout(20_000)
        context.tracing.start(screenshots=True, snapshots=True, sources=True)
        yield context
        try:
            context.tracing.stop()
        except Exception:
            pass
        context.close()
        browser.close()


@pytest.fixture(scope="session")
def recorder():
    return Recorder()


@pytest.fixture(scope="session")
def session_page(browser_context, recorder):
    page = browser_context.new_page()
    recorder.attach(page)
    return page


@pytest.fixture(scope="session")
def account(session_page):
    """A new account, created through the sign-up page; the session stays signed in for the run."""
    email = f"e2e-{int(time.time())}@example.com"
    # sign_up waits on the path, not a pattern over the whole address: "/signup?redirect=/chat" already contains
    # "/chat", and matching it returned before sign-up finished (the next navigation then cancelled it)
    sign_up(session_page, email)
    return {"email": email, "password": PASSWORD}


def wait_for_path(page: Page, path: str, timeout: float = 30_000) -> None:
    page.wait_for_url(lambda url: urlsplit(url).path == path, timeout=timeout)


def sign_up(page: Page, email: str, redirect: str = "/chat") -> None:
    page.goto(f"/signup?redirect={redirect}")
    page.get_by_label("Email address").fill(email)
    page.get_by_label("Password", exact=True).fill(PASSWORD)
    page.get_by_label("Confirm password").fill(PASSWORD)
    page.get_by_role("button", name="Create account").click()
    wait_for_path(page, redirect)


def promote_to_admin(email: str) -> None:
    """Make an account an administrator, in the e2e database only (as scripts/create_admin.py --promote would)."""
    import psycopg2

    url = urlsplit(os.environ["DATABASE_URL"].replace("+asyncpg", ""))
    if url.path.lstrip("/") != "visa_chatbot_e2e":
        raise RuntimeError(f"refusing to change users outside visa_chatbot_e2e (DATABASE_URL names {url.path})")
    conn = psycopg2.connect(dbname="visa_chatbot_e2e", user=url.username, password=url.password,
                            host=url.hostname, port=url.port or 5432)
    with conn, conn.cursor() as cur:
        cur.execute("UPDATE users SET is_admin = TRUE WHERE email = %s", (email,))
        if cur.rowcount != 1:
            raise RuntimeError(f"no user {email} to promote")
    conn.close()


@pytest.fixture
def fresh_page(browser_context, request):
    """A second, separate browser session (its own cookies). Failure evidence: screenshot and page HTML."""
    context = browser_context.browser.new_context(base_url=BASE_URL, viewport={"width": 1280, "height": 860})
    context.set_default_timeout(20_000)
    page = context.new_page()
    yield page
    rep = getattr(request.node, "rep_call", None)
    if rep is not None and rep.failed:
        folder = ARTIFACTS / re.sub(r"[^\w.-]+", "_", request.node.name)
        folder.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(folder / "failure.png"), full_page=True)
        (folder / "page.html").write_text(page.content(), encoding="utf-8")
    context.close()


@pytest.fixture
def page(request, session_page, browser_context, recorder, account) -> Page:
    """The signed-in page, with this test's trace chunk; the failure evidence is saved after the test."""
    recorder.clear()
    name = re.sub(r"[^\w.-]+", "_", request.node.name)
    browser_context.tracing.start_chunk(title=name)
    yield session_page
    failed = getattr(request.node, "rep_call", None) is not None and request.node.rep_call.failed
    folder = ARTIFACTS / name
    if failed or os.environ.get("E2E_TRACE") == "always":
        folder.mkdir(parents=True, exist_ok=True)
        browser_context.tracing.stop_chunk(path=str(folder / "trace.zip"))
    else:
        browser_context.tracing.stop_chunk()
    if failed:
        try:
            session_page.screenshot(path=str(folder / "failure.png"), full_page=True)
            (folder / "page.html").write_text(session_page.content(), encoding="utf-8")
        except Exception as e:
            (folder / "capture_error.txt").write_text(str(e), encoding="utf-8")
        (folder / "console.txt").write_text("\n".join(recorder.console) or "(none)", encoding="utf-8")
        (folder / "network.txt").write_text("\n".join(recorder.network) or "(none)", encoding="utf-8")
        # The cause in the CI log itself, without downloading anything
        errors = [line for line in recorder.console if line.startswith(("[error]", "[pageerror]"))]
        print(f"\n--- {name}: url {session_page.url}")
        print("--- console errors:\n" + ("\n".join(errors[-15:]) or "(none)"))
        print("--- failed requests:\n" + ("\n".join(recorder.network[-15:]) or "(none)"))
        print(f"--- evidence: {folder}")
