from typing import Any, Dict, List, Literal, Optional
from pydantic_settings import BaseSettings
from pydantic import SecretStr, validator, Field
import os
import re

TEST_ENVIRONMENTS = ("test", "testing", "pytest")
MIN_SECRET_KEY_LENGTH = 32
PLACEHOLDER_SECRET_MARKERS = ("your-secret-key", "change-in-production", "changeme", "replace-me")


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""
    
    # Application
    APP_NAME: str = "Overseas Visa Chatbot API"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    
    # Security
    SECRET_KEY: str = Field(default_factory=lambda: os.getenv("SECRET_KEY", ""))
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 30
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    
    # Database
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/visa_chatbot"
    DATABASE_POOL_SIZE: int = 10
    DATABASE_MAX_OVERFLOW: int = 20
    DATABASE_AUTO_CREATE_TABLES: bool = False
    # NullPool: open a fresh connection per session. Used by the test suite, where every test runs on
    # its own event loop and pooled asyncpg connections can't be reused across loops.
    DATABASE_USE_NULL_POOL: bool = False
    SQL_ECHO: bool = False
    
    # Redis
    REDIS_URL: str = "redis://127.0.0.1:6379/0"
    
    # Ollama (local LLM and embeddings)
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2:3b"
    OLLAMA_EMBEDDING_MODEL: str = "nomic-embed-text"  # pull with: ollama pull nomic-embed-text
    # Non-streaming calls must finish entirely within this (CPU inference ~7 tok/s -> 700 tokens ~100 s)
    OLLAMA_REQUEST_TIMEOUT_SECONDS: float = 180.0
    # Streaming calls: maximum gap between tokens (includes first-token latency / model load)
    OLLAMA_STREAM_IDLE_TIMEOUT_SECONDS: float = 90.0
    # Model context window. Ollama's default can silently truncate the prompt (system + sources + history).
    OLLAMA_NUM_CTX: int = 4096
    # Ask thinking-capable models to skip hidden reasoning (a CPU can't afford it). Some builds ignore this.
    OLLAMA_THINK: bool = False

    # Which API the chat models are called through (M5.7). "ollama" = Ollama's own /api/chat (the default).
    # "openai" = an OpenAI-compatible /chat/completions server (vLLM or TGI on a GPU; Ollama serves one at /v1 too,
    # so this can be run and evaluated locally). Embeddings stay on Ollama either way: moving them means re-embedding
    # the knowledge base. Model names are the server's own (Ollama tags, or e.g. "Qwen/Qwen3-8B" on vLLM).
    LLM_BACKEND: Literal["ollama", "openai"] = "ollama"
    LLM_OPENAI_BASE_URL: str = "http://localhost:11434/v1"
    LLM_OPENAI_API_KEY: Optional[SecretStr] = None
    # Extra JSON fields for every OpenAI-backend request, e.g. {"chat_template_kwargs": {"enable_thinking": false}}
    # to stop Qwen3 thinking on vLLM. Ollama's num_ctx / num_gpu / think options don't exist on this API: set the
    # context length on the server itself (Ollama's default, 4096, equals OLLAMA_NUM_CTX).
    LLM_OPENAI_EXTRA_BODY: Dict[str, Any] = {}
    # User questions and profile details reach the model server. Off: the OpenAI backend must be on this machine
    # (localhost). A remote GPU server is the owner's decision (principle: user data never leaves the machine).
    LLM_REMOTE_ALLOWED: bool = False

    # Rule sections by meaning (M5.2b): when the rule engine's keywords find no section, the nearest labelled reference
    # questions (local embeddings) pick one. Off = keywords only.
    RULE_SECTION_MATCHING: bool = True

    # LLM gateway (M0.4). Per-role models; empty = OLLAMA_MODEL.
    LLM_MODEL_PLANNER: Optional[str] = None    # question analysis / decomposition
    LLM_MODEL_ANSWER: Optional[str] = None     # grounded answer writing
    LLM_MODEL_VERIFIER: Optional[str] = None   # claim checks against sources
    LLM_MODEL_AGENT: Optional[str] = None      # the agent loop's decisions (M5.3); qwen3:4b decided better than 3b
    # Input guardrail second layer (M4.5): qwen3:4b refused 0/95 legitimate questions and caught 8/12 harmful or
    # injection messages the regex layer misses; llama3.2:3b caught 2/12, phi4-mini refused 2 legitimate questions
    LLM_MODEL_MONITOR: Optional[str] = "qwen3:4b"
    MONITOR_ENABLED: bool = True
    MONITOR_DENY_CONFIDENCE: float = 0.8   # refuse only harmful / injection verdicts at least this confident
    # Backup model (M0.4b): answers instead when the primary times out, errors (5xx/404) or replies empty.
    # At most one swap per request; empty = no failover.
    LLM_FALLBACK_MODEL: Optional[str] = None
    # Models run on CPU only (num_gpu=0). On a small GPU (MX330, 2 GB) Ollama evicts one model to fit another
    # into VRAM, costing ~30 s per primary<->monitor switch; keeping the monitor off the GPU lets both stay loaded.
    LLM_CPU_ONLY_MODELS: List[str] = []
    # A CPU serves one generation at a time well; extra calls wait in a queue (per process).
    LLM_MAX_CONCURRENT_CALLS: int = 1
    LLM_QUEUE_TIMEOUT_SECONDS: float = 300.0   # give up waiting for a free slot after this
    # Share the slots across processes via Redis (API + all workers use one Ollama). Off = per-process queue.
    LLM_GLOBAL_QUEUE: bool = True

    # Celery redelivery (M0.6a). A task whose worker died stays "unacked" in Redis; after this many seconds it is
    # put back on its queue. Must exceed the longest task (answer budget D3 = 5 min), or a task still running
    # would be delivered twice. On Windows (--pool=solo) kombu never restores by itself: see app/workers/maintenance.py.
    CELERY_VISIBILITY_TIMEOUT_SECONDS: int = 900

    # Answer jobs (M0.6b): long answers run as Celery jobs that publish progress events to Redis
    ANSWER_JOB_BUDGET_SECONDS: int = 300   # D3: 5 minutes per answer, then the job stops with error "time_budget"
    ANSWER_JOB_TTL_SECONDS: int = 3600     # job state and events expire from Redis after this
    SSE_HEARTBEAT_SECONDS: float = 15.0    # idle event streams send a heartbeat so proxies keep them open
    # A job nobody has picked up (no worker running): tell the user after this long, give up after the second
    JOB_QUEUED_WARN_SECONDS: float = 20.0
    JOB_QUEUED_GIVE_UP_SECONDS: float = 180.0

    # Request traces (M0.5): one PII-redacted record per chat request, deleted after the retention period (D7)
    TRACES_ENABLED: bool = True
    TRACE_RETENTION_DAYS: int = 30

    # Claim checks on the verified path (M4.2): the code check always blocks; the model check only marks a part
    # "partially verified" (it rejected 21-25% of correct claims on every local model) and adds ~7 s per claim
    VERIFY_CLAIMS_WITH_MODEL: bool = True
    # Iteration (M4.3): a verified-path part that isn't verified gets one more round (refined search, new chunks),
    # unless this much of the request has already passed
    VERIFIED_MAX_ROUNDS: int = 2
    VERIFIED_RETRY_BEFORE_SECONDS: float = 150.0
    # Time budget (M6.3): once this much of the request has passed, no new part is started; the parts checked so far
    # are returned and the rest are labelled "not reached". Below ANSWER_JOB_BUDGET_SECONDS by more than one part's
    # check, so the answer arrives before the job is stopped.
    VERIFIED_PARTS_BEFORE_SECONDS: float = 210.0
    # Verified-answer cache (M4.6, Redis): keyed by the question and every version an answer depends on
    VERIFIED_CACHE_ENABLED: bool = True
    VERIFIED_CACHE_TTL_SECONDS: int = 7 * 24 * 3600

    # Triage (M1.2): off = no triage; shadow = triage every question and trace the decision, answers unchanged;
    # on = route verified questions to the verified path. On by default since 2026-10-27: 60/68 on the evaluation
    # (3 runs) against 54/68 for the fast path alone, no critical regressions, no ungrounded numbers (3 before)
    AGENT_MODE: str = "on"
    # Agent loop (M5.3): on the verified path the model chooses actions (tools, ask the user, answer) and code validates
    # them; off until it matches the evaluation baseline. Each decision is one model call. Measured 2026-10-28 on
    # tests/data/agentic_cases.json with qwen3:4b deciding: 7/16 tasks, ask decision 12/16 (targets 12 and 14);
    # llama3.2:3b deciding: 2/8 on dev (it asked in almost every case). The bake-off (M5.7) and stronger models decide.
    AGENT_LOOP: bool = False
    AGENT_MAX_STEPS: int = 6
    # Reflection (M5.6): for parts that fail the evidence checks, the agent chooses the next attempt (search again,
    # rules, live fetch, restate, finish) this many times per answer; 0 = code's own single retry only (M4.3)
    AGENT_REFLECT_STEPS: int = 2
    # Clarifying questions (M5.4): a paused agent run waits in LangGraph's Postgres checkpointer, in its own database
    # (default: DATABASE_URL's server, database visa_chatbot_agent; create it with scripts/setup_agent_db.py). The
    # next message in the conversation within AGENT_PAUSE_TTL_SECONDS is the reply; unanswered runs are deleted after
    # AGENT_CHECKPOINT_RETENTION_HOURS (they hold the question, the reply and profile details).
    # Measured 2026-11-04 with qwen3:4b deciding: dev 4/8 tasks (ask decision 6/8), holdout_2 2/8 (4/8, measured
    # once). It asked in none of the 6 cases that need a question (on one it assumed a family size instead), so pause
    # and resume are proven by tests (incl. a resume in another process from Postgres), not yet by this model.
    AGENT_CHECKPOINT_URL: Optional[str] = None
    AGENT_PAUSE_TTL_SECONDS: int = 1800
    AGENT_CHECKPOINT_RETENTION_HOURS: int = 24
    # Live fetch (M5.5a): the agent may fetch one official registry page now (exact registry URL, fixed headers);
    # used for the current answer only, cached in Redis, never stored in the knowledge base without review (M5.5b)
    LIVE_FETCH_ENABLED: bool = True
    LIVE_FETCH_CACHE_SECONDS: int = 6 * 3600
    LIVE_FETCH_TIMEOUT_SECONDS: float = 20.0
    LIVE_FETCH_MAX_BYTES: int = 3_000_000
    LIVE_FETCH_MAX_CHARS: int = 40_000
    LIVE_FETCH_MIN_INTERVAL_SECONDS: float = 1.0
    # Verified-path queue (M1.4, used when AGENT_MODE=on): verified answers share one CPU, so they wait in line
    VERIFIED_JOBS_IN_FLIGHT_PER_USER: int = 3   # 1 running + 2 waiting; more is refused (429)
    VERIFIED_JOBS_PER_HOUR: int = 10            # per user; more is refused (429)
    VERIFIED_JOB_ESTIMATE_SECONDS: float = 90.0  # wait estimate until real job times are measured

    # RAG generation budget
    RAG_TOP_K: int = 4                    # chunks retrieved per question
    RAG_CONTEXT_CHARS: int = 4000         # max source text given to the model (~1,000 tokens)
    # Sections of one page that end with the same sentence leave chunks that start alike and crowd out the one
    # with the figure; merge them with the chunks before them (app/services/repeated_chunks.py)
    RAG_COLLAPSE_REPEATS: bool = True
    # How much the question's rare words lift a chunk within the search pool (app/services/lexical.py); 0 = off.
    # 0.04: the smallest weight that brought "stop working and leave Canada" into the refused-permit answer, with no
    # eval case losing a phrase it needs (scripts: retrieval coverage over the eval set, 2026-11-15)
    RAG_LEXICAL_WEIGHT: float = 0.04
    # A fast-path answer loses any sentence with a money amount its sources don't state (app/services/amount_guard.py)
    AMOUNT_GUARD: bool = True
    # A fast-path answer loses copied source-header lines; one that is then empty ("[Source 1]") is asked for once
    # more, then replaced by an honest "couldn't write an answer" (app/services/answer_shape.py)
    ANSWER_SHAPE_GUARD: bool = True
    # A fast-path answer loses any sentence naming something (a capitalized word or acronym) its sources and the
    # question don't contain: the invented "Nigerian Visa Application Centre (NVAC)" (app/services/name_guard.py)
    NAME_GUARD: bool = True
    RAG_MULTI_PART_CONTEXT_CHARS: int = 6000  # verified questions with several parts (M2.3): shared between parts
    RAG_MAX_ANSWER_TOKENS: int = 450      # answer length cap (~7 tok/s on CPU -> ~1 min)
    RAG_TEMPERATURE: float = 0.0          # deterministic answers; >0 only adds run-to-run variation
    
    # Vector Database
    VECTOR_DB_TYPE: str = "chroma"  # chroma or pinecone
    CHROMA_PERSIST_DIRECTORY: str = "./chroma_data"
    PINECONE_API_KEY: str = ""
    PINECONE_ENVIRONMENT: str = ""
    PINECONE_INDEX_NAME: str = "visa-chatbot"
    
    # Celery
    CELERY_BROKER_URL: str = "redis://127.0.0.1:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://127.0.0.1:6379/2"
    
    # Stripe
    STRIPE_SECRET_KEY: str = ""
    STRIPE_WEBHOOK_SECRET: str = ""
    STRIPE_REVIEW_PRICE_ID: str = ""
    
    # Firebase
    FIREBASE_STORAGE_BUCKET: str = ""
    FCM_SERVER_KEY: str = ""  # Firebase Cloud Messaging server key
    
    # Email (SMTP)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    FROM_EMAIL: str = "noreply@pendu.app"
    FROM_NAME: str = "Pendu Visa Assistant"
    
    # Sentry
    SENTRY_DSN: str = ""
    
    # CORS
    CORS_ORIGINS: List[str] = [
        "http://localhost:3000",
        "http://localhost:3001",
        "http://localhost:8081",
        "http://127.0.0.1:3000",
        "http://127.0.0.1:3001",
    ]
    # Allow any localhost port via regex (development convenience only; never enable in production)
    CORS_ALLOW_LOCALHOST_REGEX: bool = False
    # Request rate limiting (disable only in test suites that exercise the app from one client)
    RATE_LIMIT_ENABLED: bool = True
    # Comma-separated proxy IPs whose X-Forwarded-For header is trusted for client IP resolution
    TRUSTED_PROXY_IPS: List[str] = []
    
    # Scraping
    MAX_CONCURRENT_SCRAPES: int = 5
    SCRAPE_TIMEOUT_SECONDS: int = 30
    USER_AGENT: str = "VisaChatbot/1.0"

    # Crawler Pipeline
    CRAWLER_MAX_CONCURRENT_WORKERS: int = 10
    CRAWLER_DEFAULT_MAX_DEPTH: int = 3
    CRAWLER_DEFAULT_MAX_PAGES: int = 10000
    CRAWLER_FRONTIER_TTL_DAYS: int = 7
    CRAWLER_RESPONSE_CACHE_TTL: int = 86400  # 24 hours in seconds
    # Vetted extra crawl domains (exact or "*.domain" patterns) on top of the built-in official allowlist
    CRAWLER_EXTRA_ALLOWED_DOMAINS: List[str] = []
    
    @validator("CORS_ORIGINS", "TRUSTED_PROXY_IPS", "CRAWLER_EXTRA_ALLOWED_DOMAINS", "LLM_CPU_ONLY_MODELS", pre=True)
    def parse_cors_origins(cls, v):
        if isinstance(v, str):
            return [origin.strip() for origin in v.split(",")]
        return v

    @validator("AGENT_MODE", pre=True, always=True)
    def check_agent_mode(cls, v):
        mode = str(v or "on").strip().lower()
        if mode not in ("off", "shadow", "on"):
            raise ValueError("AGENT_MODE must be off, shadow or on")
        return mode

    @validator("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND", pre=True)
    def prefer_ipv4_loopback_for_redis(cls, v):
        # On Windows "localhost" resolves to ::1 first. Redis/Memurai listen on 127.0.0.1 only, and the
        # async redis client then times out on ::1 instead of falling back, so rate limiting and token
        # revocation silently dropped to per-process memory. Use the IPv4 loopback explicitly.
        if isinstance(v, str):
            return re.sub(r"^(rediss?://(?:[^@/]*@)?)localhost(?=[:/]|$)", r"\g<1>127.0.0.1", v)
        return v

    @validator("SECRET_KEY", pre=True, always=True)
    def ensure_secret_key(cls, v, values):
        val = (v or "").strip()
        env = str(values.get("ENVIRONMENT", os.getenv("ENVIRONMENT", "development"))).lower()
        if env in TEST_ENVIRONMENTS:
            return val or "test-secret-key-32-chars-minimum-length-for-testing"
        if not val:
            raise ValueError("SECRET_KEY must be explicitly set outside test environments")
        if len(val) < MIN_SECRET_KEY_LENGTH:
            raise ValueError(f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters")
        if any(marker in val.lower() for marker in PLACEHOLDER_SECRET_MARKERS):
            raise ValueError(
                "SECRET_KEY is a placeholder value. Generate one with: "
                "python -c \"import secrets; print(secrets.token_urlsafe(48))\""
            )
        return val
    
    class Config:
        from pathlib import Path
        _backend_env = Path(__file__).resolve().parent.parent.parent / ".env"
        env_file = (str(_backend_env), ".env")
        case_sensitive = True
        extra = "ignore"


# Global settings instance
settings = Settings()
