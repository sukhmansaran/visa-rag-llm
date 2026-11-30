# Visa RAG LLM (Pendu) 🍁

> A local-first assistant for Canadian immigration (IRCC) questions: study permits, proof of funds, work rights, post-graduation pathways and visitor visas. Answers are grounded in official canada.ca pages, and hard rules (fund amounts, exemptions, score conversions) come from code, not from the language model.

Everything runs on your own machine: a **FastAPI** backend, a **Next.js 15** frontend, a small local model through **Ollama** (`llama3.2:3b`), **ChromaDB** for retrieval, **PostgreSQL** and **Redis**. No user data is sent to a third-party AI service.

[![CI](https://github.com/sukhmansaran/visa-rag-llm/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sukhmansaran/visa-rag-llm/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.12-blue?logo=python)](backend/)
[![Node](https://img.shields.io/badge/Node-20.x-green?logo=node.js)](frontend/)
[![Next.js](https://img.shields.io/badge/Next.js-15.5-black?logo=next.js)](frontend/)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-blue?logo=postgresql)](backend/alembic/)
[![License](https://img.shields.io/badge/License-AGPL%20v3-orange)](LICENSE)

> **Status:** working local MVP, not production-ready. It gives general information, not legal advice; always confirm with IRCC or a licensed consultant.

---

## 🌟 What it does

### How a question is answered
```
question ─► input checks ─► follow-up rewrite ─► triage ─┬─► fast path ─────► answer + code checks
            (code, then a                                 │
             second model)                                └─► verified path ─► parts ─► quote checked per part
                                                                                       └─► one retry if a part fails
```
1. **Input checks.** Code blocks prompt injection, harmful requests and off-topic questions without calling a model. A second, separate model (`qwen3:4b`) then classifies the message; it refuses only harmful or injection verdicts with confidence of at least 0.8, because refusing a real question is the costlier mistake. If that model is down, the answer says it was checked by code only.
2. **Follow-ups** ("Do I need language results for it?") are rewritten with the earlier question, so retrieval knows what "it" is.
3. **Triage**, done by code, picks the path. A question goes to the **verified path** when it touches a legal risk, asks about several topics, asks about eligibility, asks what is current, rests on a premise that needs checking (for example a program that has closed), or when the first search found little. Everything else takes the **fast path**.
4. **Fast path:** one model call writes the answer from the rule facts and the retrieved pages, then code checks it (section 3).
5. **Verified path:** section 4.

Every request leaves a trace of its steps, timings and model calls, with personal details removed. Administrators can read traces on the admin page; they are deleted after 30 days.

### 1. 🛡️ Rules in code, not in the model
Requirements with exact numbers are computed by a deterministic rule engine ([`rule_engine.py`](backend/app/services/rule_engine.py)) that reads dated, source-linked rules from [`ircc_rules.yaml`](backend/app/data/ircc_rules.yaml). The computed facts are handed to the model as binding facts; the model only phrases the answer.
- **Proof of funds:** IRCC's cost-of-living amounts are stored as dated schedules (for example the schedule effective 2026-09-01), so the right amount is chosen for an application date and family size.
- **Language scores:** converts IELTS, CELPIP and PTE scores to Canadian Language Benchmark (CLB) levels.
- **Provincial Attestation Letter (PAL):** checks the exemptions, including the 2026 exemption for master's and doctoral students at public DLIs.
- **Processing times and work rights:** answered from the same rules file; questions that ask for an approval guarantee get an explicit "no one can guarantee approval" fact.

Every rules section records its source URL and when it was last checked; a test fails when a section goes stale. Nothing edits this file automatically: rule changes are made by hand and re-evaluated.

### 2. 🔎 Retrieval and citations
- The official pages in the registry, [`official_sources.yaml`](backend/app/data/official_sources.yaml) (41 listed), are fetched, cleaned to their main text and stored as chunks in ChromaDB (cosine similarity). While answering, the agent and the policy watch can read only pages listed there, by exact address.
- [`RetrievalService`](backend/app/services/retrieval.py) reranks chunks by **authority tier**, so an IRCC page outranks a forum post that matches the same words:

| Tier | Source | Weight |
|---|---|---|
| 1 | Official government (canada.ca, IRCC) | 1.0 |
| 2 | DLI universities and colleges | 0.8 |
| 3 | Recognized organizations, provincial programs | 0.6 |
| 4 | Third-party and unverified | 0.3 |

- Within the search results, a chunk that contains the question's rare words (words found in few pages, such as "refused") is moved up, so a decisive sentence at the end of a long section isn't lost. Sections of one page that end with the same sentence are merged with the text before them, so near-identical chunks don't crowd out the one with the figure.
- The model is told to answer only from the retrieved text and to cite it as `[Source 1]`, `[Source 2]`…; when the sources don't cover a question it says so instead of guessing. If nothing relevant is found at all, the model is not called and the user gets a plain "no verified source" reply.

### 3. ✅ Code checks on every fast answer
After the model writes a fast-path answer, code checks it. In the chat, the text shown while it streams is then replaced by the checked answer, which is also what is saved:
- A sentence with a money amount that neither the sources nor the question state is removed, and the answer says an amount was left out.
- A sentence that names something (an office, a country, a program) that neither the sources nor the question mention is removed the same way, so an invented "visa application centre in Lagos" doesn't reach the user.
- Source headers the model copied from its context, and paragraphs it wrote twice, are removed.
- An answer that is only a citation (`[Source 1]`) is asked for once more; if the second try is no better, the user is told plainly that no answer could be written, and that reply is not cached.
- The output guardrail and the legal disclaimer (section 6) apply as well. Fast answers are cached, and the cache is invalidated when the rules or the knowledge base change.

### 4. 🔬 The verified path: every part checked against its source
- **Parts.** A question that asks several things is split into one part per question, by the model; code checks the split (one part per question asked, length limits) and falls back to a rule-based split. A part that says "their" is given the person it is about ("For my daughter at a Canadian university: …").
- **Evidence.** For each part the model returns an answer, a quote and the number of the source it quotes. Code then checks that the quote appears word for word in that source, that every number in the answer is in the quote or the question, and that a figure taken from the question doesn't replace a different figure in the quote. A quote cited under the wrong number is corrected when exactly one other source has it.
- **Claims.** Each sentence of a checked part is compared with its passage: by code (numbers, absolute words such as "always" that the passage doesn't use), which can block it, and by a model, which can only mark it "partially verified".
- **One retry.** A part that fails gets one more attempt with a different search; the new result is kept only if it checks out better.
- **What the user sees.** Each checked part carries a "Verified" badge with its source link and quote. Parts that couldn't be checked are listed separately, never shown as verified. Sensitive answers keep only parts that passed the code checks.
- **Time limit.** Parts not finished after 210 seconds are reported as not reached, and the answer gives what was checked so far.
- **Cache.** A checked answer is stored for 7 days. One with a part that failed its check, or that ran out of time, is not, so the next person gets a fresh attempt.

**Optional agent loop** (`AGENT_LOOP=True`, off by default): on the verified path the model chooses what to look up next and when to answer, and it may ask the user one clarifying question. Code checks each choice. See [Background workers](#4-background-workers) for what it can look up.

### 5. 👀 Policy watch: official pages change, the owner decides
- Every day at 04:00 UTC, each active page in the registry is fetched again (main text only) and compared with the stored copy; the priority-1 pages are also checked every 6 hours. No scheduled task stores a page: every change goes through review.
- A changed page goes to a review queue with an analysis worked out by code: the lines and numbers removed and added, the rules in `ircc_rules.yaml` whose value is no longer on the page, the stored passages that hold removed text, and the evaluation cases that read the page. The model adds a one- or two-sentence summary, kept only if every number in it is in the change; otherwise code writes the summary.
- On the admin page an administrator approves or rejects each item. Approving backs up the database and ChromaDB first, then stores exactly the text that was reviewed. Nothing enters the knowledge base or the rules file without that approval.
- While an evaluation runs, the knowledge base is frozen: approvals wait, so every case runs on the same pages. Each evaluation records the version of every page it read, and the regression gate compares a case that fails on a changed page with the main branch's code on the same pages, to tell a worse answer from a page that now says something else.

### 6. 🧱 Guardrails on both sides of the model
All three live in [`services/guardrails/`](backend/app/services/guardrails/):
- **Input** (`InputGuardrail`, then the monitor model): blocks prompt injection (including persona and multilingual attempts), harmful requests (document fraud, lying to officers), and off-topic questions before retrieval.
- **Output** (`OutputGuardrail`, `StreamingOutputValidator`): checks for code, secrets, system-prompt leaks, file paths and promised immigration outcomes. In streaming mode, text is checked as it arrives, so a violation is stopped before it reaches the user.
- **Legal disclaimer:** added to answers on high-risk topics (refusals, misrepresentation, inadmissibility, enforcement, appeals).

### 7. 🔒 Security and privacy
- JWT auth with refresh-token rotation: each refresh token works once, and logout revokes it.
- Rate limiting per verified user, and per IP on login, signup and refresh. `X-Forwarded-For` is only trusted from configured proxies. Verified answers are limited per user (3 in flight, 10 an hour).
- PII (emails, phone numbers, passport numbers, SIN, UCI, bearer tokens) is redacted from logs and from stored chat messages; user IDs in logs are HMAC-hashed.
- Users can download or delete their own data on the account page.
- File uploads: magic-byte checks (PDF, JPEG, PNG), a 10 MB limit, metadata stripping, and prompt-injection screening of document text.
- `SECRET_KEY` must be set; short or placeholder keys are rejected at startup.

### 8. 🕷️ Crawler for official sources
Modules in [`services/crawler/`](backend/app/services/crawler/): `frontier`, `robots`, `throttle`, `dedup`, `classifier`, `extractor`, `structurer`, `cache`, `job_manager`, `worker`, `ssrf_validator`.
- Only allowlisted domains (Government of Canada, EduCanada, listed DLIs) can be fetched, and DNS results are checked against private address ranges.
- Respects robots.txt, throttles per host, rotates user agents and supports an optional proxy list.
- Jobs run as Celery tasks; periodic crawls are scheduled with Celery beat.

### 9. 🗄️ Database safety
- Alembic migrations `001`–`019`. Migrating the development database backs it up first, and `scripts/backup_now.py --verify` proves a backup restores (row counts compared table by table).
- Tests never touch the development database: they use allowlisted test databases only, and the migration tests snapshot the dev database and fail if it changes.
- Automatic table creation is off by default and refused for any database outside the allowlist.

### 10. 📏 Measured, not assumed
- [`scripts/eval_rag.py`](backend/scripts/eval_rag.py) runs 68 questions (31 critical) through the full pipeline, each routed as the API would route it, and scores answers for required facts, forbidden claims, invented numbers and whether an unanswerable question is admitted as such; [`scripts/eval_gate.py`](backend/scripts/eval_gate.py) fails a change that makes a passing case fail. The current baseline on `llama3.2:3b` passes 61 of 68 (majority of 3 runs), with no forbidden claims and no invented numbers.
- [`scripts/bake_off.py`](backend/scripts/bake_off.py) compares candidate models per role (answer, planner, verifier, agent, monitor) on the same evaluations and ranks them; it changes nothing, so adopting a model still goes through the full evaluation and a pinned build.
- 40 red-team tests script the model to do what an attacker wants (fetch attacker URLs or smuggle data out in one, follow instructions hidden in a fetched page, confirm a false "fact" the user planted, loop or split a question into dozens of parts) and check that code still holds.
- GitHub Actions runs about 1,950 backend tests on every pull request, along with a dependency vulnerability audit, a lint/syntax gate and a frontend lint, build and audit. Tests that need a live Ollama model are skipped in CI and run locally.
- An end-to-end job runs the built frontend and the real backend together in a browser (sign up, fast and verified answers, a refused request, profile and readiness check, account settings, application tracker, log out), with a stand-in model. A failed run uploads traces, screenshots and every process log.

---

## 🛠️ Tech stack

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js 15.5 (App Router), React 19, TypeScript, Tailwind CSS, Lucide icons, pnpm 9.15.9 |
| **Backend** | Python 3.12, FastAPI, Uvicorn, SQLModel, Alembic, PyJWT |
| **Data** | PostgreSQL 16, Redis (Memurai on Windows), Celery 5 |
| **AI** | Ollama (`llama3.2:3b` for answers, `qwen3:4b` for the input monitor, `nomic-embed-text` for embeddings), ChromaDB 0.5 (embedded), LangGraph for the optional agent loop; chat models can also run on an OpenAI-compatible server (vLLM, TGI) on this machine (`LLM_BACKEND=openai`) |
| **Crawler** | Playwright, httpx, BeautifulSoup4 |
| **CI** | GitHub Actions (backend and frontend jobs, actions pinned by commit SHA) |

### Frontend pages
| Page | State |
|---|---|
| Chat, Readiness check, Onboarding, Login, Signup | Connected to the backend. The readiness check applies each verified rule (funds, PAL, letter of acceptance, biometrics) to the student's own details: what is met, what to do, no score |
| Dashboard, Applications, SOP writer | Connected to the backend: they show the signed-in user's own data |
| Account, Privacy, Terms | Change your name or password, sign out everywhere, download or delete your own data (password and the word DELETE required); what is stored and for how long; information, not legal advice |
| Admin (administrators only) | Review queue for pages the agent fetched (diff, approve, reject) and a read-only view of request traces |

---

## 📂 Project structure

```
├── backend/
│   ├── app/
│   │   ├── api/v1/          # REST endpoints (auth, chat, readiness, account, documents, crawler, ingest, ...)
│   │   ├── core/            # Config, database, security, middleware, logging, token store
│   │   ├── agent/           # Optional agent loop (LangGraph), its next-step choice and paused-run storage
│   │   ├── data/            # ircc_rules.yaml (dated, source-linked rules), official_sources.yaml (page registry)
│   │   ├── models/          # SQLModel tables
│   │   ├── prompts/         # Versioned prompts, locked by hash
│   │   ├── services/        # rag_pipeline, triage, decomposition, evidence, claims, retrieval, lexical,
│   │   │                    # rule_engine, amount_guard, answer_shape, tools, policy_watch, review_queue,
│   │   │                    # llm, guardrails/, crawler/, ingestion/
│   │   └── workers/         # Celery app, tasks and schedules
│   ├── alembic/             # Migrations 001–015
│   ├── scripts/             # Source seeding, RAG evaluation, Celery start scripts
│   └── tests/               # pytest suite
├── frontend/
│   └── src/
│       ├── app/             # Next.js pages
│       ├── components/      # Shared UI
│       └── lib/             # Auth helpers
└── .github/workflows/       # CI
```

The `Dockerfile` and `docker-compose.yml` in `backend/` have not been tested recently; the supported setup is the local one below.

---

## 🚀 Quick start (Windows, local)

### Prerequisites
- Python 3.12
- PostgreSQL 16, with two databases: `visa_chatbot` (development) and `visa_chatbot_test` (tests)
- Redis on `127.0.0.1:6379`. On Windows, use [Memurai](https://www.memurai.com/).
- Node.js 20 and pnpm (`npm install -g pnpm@9.15.9`)
- [Ollama](https://ollama.com/) running, with the models pulled:
  ```powershell
  ollama pull llama3.2:3b
  ollama pull qwen3:4b
  ollama pull nomic-embed-text
  ```

> **Windows Smart App Control:** when it is on, Windows may refuse to load unsigned compiled Python files it has no reputation for. `chroma-hnswlib` (ChromaDB's index) is compiled during install on Windows, so it is the likely one: the error is `DLL load failed while importing hnswlib: An Application Control policy has blocked this file`. Smart App Control has no per-file exception. Running the backend in WSL2 avoids it.

### One command (after the first-time setup below)
```powershell
cd backend
.\scripts\start_all.ps1
```
It checks PostgreSQL (and migrations), Redis, Ollama (and the pinned model builds), settings, the knowledge base,
frontend packages and free ports, and stops with the fix if something is missing. Then it opens a window each for
the API, the three workers, the scheduler and the frontend, waits for the API, and prints the URLs.
`python scripts/preflight.py` runs just the checks.

### 1. Backend
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
Copy-Item .env.example .env
# Set SECRET_KEY in .env (at least 32 characters; placeholders are rejected). Generate one with:
python -c "import secrets; print(secrets.token_urlsafe(48))"
# Also set DATABASE_URL in .env to your visa_chatbot database.
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```
The API runs at `http://localhost:8000`, with Swagger UI at `/docs`.

### 2. Knowledge base
The chatbot answers from the pages you ingest. Register the official sources, then fetch, chunk and embed them (needs Ollama running and Playwright's Chromium):
```powershell
cd backend
playwright install chromium
python scripts/verify_registry.py       # checks every page in app/data/official_sources.yaml is live and allowed
python scripts/sync_sources.py --apply  # registers those pages as sources
python scripts/run_initial_ingestion.py # fetches them and stores the chunks in ChromaDB
```
Without ingested sources, rule-based questions still work, but other answers will say the sources don't cover the question.

### 3. Frontend
```powershell
cd frontend
pnpm install
pnpm dev
```
The web app runs at `http://localhost:3000`.

### 4. Background workers
Run each in its own terminal:
```powershell
cd backend
.\scripts\start_celery_worker.ps1 -Role answers -Name answers1   # chat answers
.\scripts\start_celery_worker.ps1 -Role background -Name bg1     # ingestion, crawling, maintenance
.\scripts\start_celery_worker.ps1 -Role verified -Name verified1 # verified answers (AGENT_MODE=on, the default)
.\scripts\start_celery_beat.ps1                                  # schedules periodic jobs; run exactly one
```
Workers use `--pool=solo` (Windows has no prefork), so each runs one task at a time. Keeping answers on
their own worker stops a long ingestion or crawl from holding up chat. A single `start_celery_worker.ps1`
with no `-Role` serves every queue, which is fine for a quick try.

The web chat needs the answers worker, and the verified worker for questions triage sends to the verified
path: without the right one, the chat shows "Waiting for the answer service" and gives up after 3 minutes. The direct `/chat/answer` API endpoints don't use workers.

`AGENT_MODE` (in `backend/.env`) controls triage, which decides whether a question needs the slower verified
path: `on` (the default) sends verified questions to their own queue and worker, with a place in line shown in the chat and per-user limits
(`VERIFIED_JOBS_IN_FLIGHT_PER_USER`, `VERIFIED_JOBS_PER_HOUR`); `shadow` only records the decision in the
request trace and answers everything on the fast path; `off` skips triage. Questions not in English
get a fixed reply (Pendu answers in English only for now) without a model call.

`AGENT_LOOP=True` (off by default) turns on the agent on the verified path (a LangGraph graph). The model
chooses what to look up next (the rules, a knowledge-base search, the user's saved profile, IRCC's
processing-times link, or a fresh copy of an official page), when to answer, and whether to ask the user one
clarifying question. The chat lists each step in plain words ("Looked up the official rules", "Checked a part
against its source") while it works, and keeps the list under the answer. Each checked part gets a "Verified" badge with its source
link and quote; anything that couldn't be checked is listed separately. When part of an answer fails the checks, it also chooses what to try next (search again,
look up the rules, fetch the page, rephrase); the new attempt is kept only if it checks out better. A fresh copy comes only from a page in the official source registry, by its exact address, with
fixed request headers, so nothing from your question leaves the machine; it is used for that answer only. Code checks
every choice, and the answer still goes through the evidence checks. When the agent asks, its run is paused
and saved, and the user's next message resumes it from the same point, even after a worker restart. Paused
runs are stored in their own database; create it once with:
```powershell
cd backend
python scripts/setup_agent_db.py      # creates visa_chatbot_agent and LangGraph's checkpoint tables
```

---

## 🧪 Tests

```powershell
cd backend
pytest                                   # full suite; live-model tests skip if Ollama is not running
pytest tests/test_migration_010_disposable.py -v   # migration up/down on a throwaway database
python scripts/eval_rag.py               # answer-quality evaluation (needs Ollama and an ingested knowledge base)
python scripts/e2e_run.py                # end-to-end: the built frontend, API, worker, PostgreSQL and Redis in a browser
```

The end-to-end run uses its own database (`visa_chatbot_e2e`, recreated each time), Redis databases 13–15 and a
stand-in model, so it needs no Ollama and touches no development data. It needs ports 8000, 3100 and 11555 free.
When a flow fails, `backend/e2e_artifacts/` holds a Playwright trace (`python -m playwright show-trace trace.zip`),
a screenshot, the page HTML, console and network errors, and every process's log; CI uploads the same folder.

```powershell
cd frontend
pnpm run lint
pnpm run build
```

---

## 📄 License

Licensed under the [GNU Affero General Public License v3.0](LICENSE).
