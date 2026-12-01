"""
M5.7: the gateway's second backend, an OpenAI-compatible /chat/completions server (vLLM, TGI, or Ollama's /v1).

The server is an httpx.MockTransport, so the real request building and response parsing run. The Ollama backend
(the default) is covered by test_llm_gateway.py and must not change.
"""

import json
from typing import List

import httpx
import pytest
from pydantic import BaseModel, Field, SecretStr

from app.core.config import settings
from app.core.exceptions import AIServiceUnavailableError
from app.services.llm import OllamaService, chat_served_by_ollama, llm_request_scope, record_llm_calls

USAGE = {"prompt_tokens": 812, "completion_tokens": 140, "total_tokens": 952}


class SubQuestions(BaseModel):
    sub_questions: List[str] = Field(min_length=1, max_length=4)
    needs_rules: bool


def completion(content: str, **extra) -> dict:
    return {"id": "c1", "object": "chat.completion", "model": "m",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": USAGE, **extra}


def make_service(handler) -> OllamaService:
    service = OllamaService()
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    service._get_client = lambda: client
    return service


@pytest.fixture
def openai_backend(monkeypatch):
    monkeypatch.setattr(settings, "LLM_BACKEND", "openai")
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://127.0.0.1:8001/v1")
    monkeypatch.setattr(settings, "LLM_OPENAI_API_KEY", None)
    monkeypatch.setattr(settings, "LLM_OPENAI_EXTRA_BODY", {})
    monkeypatch.setattr(settings, "LLM_REMOTE_ALLOWED", False)


# ---------------------------------------------------------------- requests

@pytest.mark.asyncio
async def test_a_chat_call_posts_an_openai_request_and_reads_the_reply(openai_backend):
    sent = []

    def handler(request):
        sent.append((request.url, request.headers, json.loads(request.content)))
        return httpx.Response(200, json=completion("answer text"))

    with record_llm_calls() as calls:
        assert await make_service(handler).generate_answer("sys", "q", temperature=0.2, max_tokens=99) == "answer text"

    url, headers, body = sent[0]
    assert str(url) == "http://127.0.0.1:8001/v1/chat/completions"
    assert "authorization" not in headers
    assert body["model"] == settings.OLLAMA_MODEL and body["stream"] is False
    assert (body["temperature"], body["max_tokens"]) == (0.2, 99)
    assert body["messages"][0] == {"role": "system", "content": "sys"}
    # Ollama-only fields have no meaning here and are not sent
    assert not {"options", "think", "format", "response_format", "stream_options"} & set(body)
    assert (calls[0].prompt_tokens, calls[0].output_tokens, calls[0].ok) == (812, 140, True)


@pytest.mark.asyncio
async def test_the_api_key_and_extra_fields_are_sent(openai_backend, monkeypatch):
    monkeypatch.setattr(settings, "LLM_OPENAI_API_KEY", SecretStr("sk-local-test"))
    monkeypatch.setattr(settings, "LLM_OPENAI_EXTRA_BODY", {"chat_template_kwargs": {"enable_thinking": False}})
    sent = []

    def handler(request):
        sent.append((request.headers, json.loads(request.content)))
        return httpx.Response(200, json=completion("ok"))

    await make_service(handler).generate_answer("sys", "q")
    headers, body = sent[0]
    assert headers["authorization"] == "Bearer sk-local-test"
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.parametrize("server, think, sent", [
    ("http://localhost:11434/v1", False, "none"),   # Ollama's /v1: its think=false, or qwen3 thinks before the JSON
    ("http://localhost:11434/v1", True, None),      # thinking wanted: nothing sent
    ("http://localhost:8000/v1", False, None),      # vLLM: LLM_OPENAI_EXTRA_BODY handles thinking there
])
def test_thinking_is_turned_off_on_ollamas_openai_api_only(openai_backend, monkeypatch, server, think, sent):
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", server)
    monkeypatch.setattr(settings, "OLLAMA_THINK", think)
    payload = OllamaService._payload("qwen3:4b", [{"role": "user", "content": "q"}], stream=False,
                                     temperature=0.0, max_tokens=60, json_schema={"type": "object"})
    assert payload.get("reasoning_effort") == sent


@pytest.mark.asyncio
async def test_timings_are_read_when_the_server_sends_them(openai_backend):
    timings = {"prompt_ms": 4000, "predicted_ms": 20000}
    service = make_service(lambda request: httpx.Response(200, json=completion("ok", timings=timings)))
    with record_llm_calls() as calls:
        await service.generate_answer("sys", "q")
    assert (calls[0].prompt_s, calls[0].generation_s, calls[0].total_s) == (4.0, 20.0, 24.0)
    assert calls[0].tokens_per_second == 7.0


@pytest.mark.asyncio
async def test_a_stream_reads_server_sent_events_and_the_final_usage(openai_backend):
    events = [
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": "Hello "}}]},
        {"choices": [{"index": 0, "delta": {"content": "world"}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
        {"choices": [], "usage": USAGE},
    ]
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, text=body)

    with record_llm_calls() as calls:
        chunks = [c async for c in make_service(handler).generate_answer_stream("sys", "q")]

    assert "".join(chunks) == "Hello world"
    assert sent[0]["stream"] is True and sent[0]["stream_options"] == {"include_usage": True}
    assert calls[0].mode == "stream" and calls[0].ok
    assert (calls[0].prompt_tokens, calls[0].output_tokens) == (812, 140)


@pytest.mark.asyncio
async def test_a_structured_call_sends_the_schema_and_retries_once_on_invalid_json(openai_backend):
    replies = iter(['{"sub_questions": []}', '{"sub_questions": ["a"], "needs_rules": true}'])
    sent = []

    def handler(request):
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=completion(next(replies)))

    result = await make_service(handler).structured_call(SubQuestions, "sys", "q")

    assert result == SubQuestions(sub_questions=["a"], needs_rules=True)
    assert sent[0]["response_format"] == {"type": "json_schema",
                                          "json_schema": {"name": "reply", "schema": SubQuestions.model_json_schema()}}
    assert sent[1]["messages"][-1]["content"].startswith("Your reply did not match the required JSON schema")


@pytest.mark.asyncio
async def test_failover_works_the_same_on_this_backend(openai_backend, monkeypatch):
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODEL", "backup-model")
    models = []

    def handler(request):
        models.append(json.loads(request.content)["model"])
        if len(models) == 1:
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        return httpx.Response(200, json=completion("from the backup"))

    with llm_request_scope():
        assert await make_service(handler).generate_answer("sys", "q") == "from the backup"
    assert models == [settings.OLLAMA_MODEL, "backup-model"]


# ---------------------------------------------------------------- user data stays on this machine

@pytest.mark.asyncio
@pytest.mark.parametrize("url", ["https://gpu.example.com/v1", "http://10.0.0.5:8000/v1", "http://192.168.1.20:8000/v1"])
async def test_a_server_on_another_machine_is_refused_unless_the_owner_allowed_it(openai_backend, monkeypatch, url):
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", url)
    sent = []

    def handler(request):
        sent.append(request)
        return httpx.Response(200, json=completion("ok"))

    with pytest.raises(AIServiceUnavailableError) as refused:
        await make_service(handler).generate_answer("sys", "my private question")
    assert refused.value.details == {"reason": "remote_not_allowed"}
    with pytest.raises(AIServiceUnavailableError):
        [c async for c in make_service(handler).generate_answer_stream("sys", "my private question")]
    assert sent == []                                                   # nothing left the machine

    monkeypatch.setattr(settings, "LLM_REMOTE_ALLOWED", True)
    assert await make_service(handler).generate_answer("sys", "q") == "ok"


@pytest.mark.parametrize("url", ["http://localhost:8000/v1", "http://127.0.0.1:11434/v1", "http://[::1]:8000/v1"])
def test_servers_on_this_machine_are_allowed(openai_backend, monkeypatch, url):
    from app.services.llm import openai_base_url

    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", url + "/")
    assert openai_base_url() == url


# ---------------------------------------------------------------- model builds (pins)

def test_chat_models_count_as_ollamas_only_when_the_server_is_ollama(openai_backend, monkeypatch):
    monkeypatch.setattr(settings, "OLLAMA_BASE_URL", "http://localhost:11434")
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://localhost:11434/v1")
    assert chat_served_by_ollama()
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://127.0.0.1:11434/v1")  # same Ollama, other spelling
    assert chat_served_by_ollama()
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://localhost:8000/v1")   # vLLM
    assert not chat_served_by_ollama()
    monkeypatch.setattr(settings, "LLM_BACKEND", "ollama")
    assert chat_served_by_ollama()


@pytest.mark.asyncio
async def test_pins_say_a_vllm_model_cant_be_checked_and_still_check_the_embeddings(openai_backend, monkeypatch):
    from app.services import model_pins

    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://localhost:8000/v1")
    monkeypatch.setattr(settings, "MONITOR_ENABLED", False)
    monkeypatch.setattr(settings, "AGENT_LOOP", False)
    monkeypatch.setattr(settings, "LLM_FALLBACK_MODEL", None)

    async def installed(*args, **kwargs):
        return {"nomic-embed-text:latest": "e" * 64, f"{settings.OLLAMA_MODEL}": "a" * 64}

    monkeypatch.setattr(model_pins, "installed_digests", installed)
    monkeypatch.setattr(model_pins, "load_pins", lambda path=None: {
        "nomic-embed-text:latest": {"digest": "e" * 64}, settings.OLLAMA_MODEL: {"digest": "a" * 64}})

    report = await model_pins.check_pins()
    statuses = {m.model: m.status for m in report.models}
    assert statuses["nomic-embed-text:latest"] == "ok"
    assert statuses[settings.OLLAMA_MODEL] == "not_checkable"
    assert not report.ok
    assert any("can't be checked against a pin" in p for p in report.problems())


@pytest.mark.asyncio
async def test_no_build_digest_is_claimed_for_a_model_on_another_server(openai_backend, monkeypatch):
    monkeypatch.setattr(settings, "LLM_OPENAI_BASE_URL", "http://localhost:8000/v1")
    asked = []
    service = make_service(lambda request: asked.append(request) or httpx.Response(200, json={"models": []}))
    assert await service.model_digest("Qwen/Qwen3-8B") is None
    assert asked == []
