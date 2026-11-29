"""A fast-path answer keeps no sentence naming something its sources don't (app/services/name_guard.py)."""

import pytest

from app.core.config import settings
from app.services import name_guard
from app.services import rag_pipeline as rp
from app.services.cache_service import intent_cache
from app.services.step_labels import describe
from app.services.tracing import TraceRecorder, activate_trace
from app.services.triage import routed_as

BIOMETRICS = ("If you need to give biometrics, you will receive a biometrics instruction letter. Find a visa "
              "application centre near you and book an appointment.")
LAGOS_Q = "Where is the nearest visa application centre to give my biometrics in Lagos?"


def test_the_invented_lagos_office_goes():
    answer = ("- The nearest Visa Application Centre (VAC) to give biometrics in Lagos is the Nigerian Visa "
              "Application Centre (NVAC) in Lagos, Nigeria.\n\n- You can find the address for the NVAC on the "
              "official website of the Canadian government.")
    text, removed = name_guard.check(answer, BIOMETRICS, LAGOS_Q)
    assert removed == 2 and text == name_guard.NOTHING_LEFT


def test_a_supported_sentence_stays_and_the_note_says_what_went():
    answer = ("You will receive a biometrics instruction letter. [Source 1] The Nigerian office in Lagos takes "
              "walk-ins.")
    text, removed = name_guard.check(answer, BIOMETRICS, LAGOS_Q)
    assert removed == 1
    assert text.startswith("You will receive a biometrics instruction letter. [Source 1]")
    assert "Nigerian" not in text and "I left out a detail" in text


def test_names_from_the_question_or_the_context_are_fine():
    context = "You must take IELTS General Training or CELPIP-General for Express Entry."
    answer = "For Express Entry, take IELTS General Training or CELPIP-General. [Source 1]"
    assert name_guard.check(answer, context, "Which IELTS test is accepted?") == (answer, 0)


def test_an_acronym_defined_from_known_words_is_fine():
    answer = "Book your appointment at a Visa Application Centre (VAC)."
    assert name_guard.check(answer, BIOMETRICS, "Where do I give biometrics?") == (answer, 0)


def test_the_first_word_and_everyday_names_are_not_flagged():
    answer = "Yes. Most travellers need a visitor visa. Check the IRCC website, Canadian or not."
    context = "travellers need a visitor visa"
    assert name_guard.check(answer, context, "Do all travellers need a visa?") == (answer, 0)


def test_outside_knowledge_with_a_name_goes():
    answer = ("- The Canada Express Study Pass is not an official program name.\n\n- The Express Entry program is "
              "for skilled workers, not students.")
    context = "Study permit: who can apply. Canada Express Study Pass is not listed; this is not an official program name."
    text, removed = name_guard.check(answer, context, "What are the requirements for the Canada Express Study Pass?")
    assert removed == 1 and "not an official program name" in text and "skilled workers" not in text


def test_label():
    assert describe({"name": "name_guard", "removed": 2}) == "Left out 2 sentences naming something the official sources don't"
    assert describe({"name": "name_guard", "removed": 0}) is None


# --- in the pipeline (fast path, both modes) ---

@pytest.fixture
def fast(fake_llm, monkeypatch):
    async def retrieve(query, **_):
        return [{"text": BIOMETRICS, "score": 0.85, "authority_tier": 1, "freshness_weight": 1.0,
                 "metadata": {"url": "https://www.canada.ca/en/biometrics.html", "title": "Biometrics"}}]

    async def no_tourist(*_):
        return ""

    monkeypatch.setattr(rp.retrieval_service, "retrieve", retrieve)
    monkeypatch.setattr(rp, "get_tourist_context", no_tourist)
    monkeypatch.setattr(rp.rule_engine, "try_rule_answer", lambda *a, **k: None)
    fake_llm.when(r"User Question:", "You will receive a biometrics instruction letter. [Source 1]\n\n"
                                     "The Nigerian Visa Application Centre (NVAC) in Lagos takes walk-ins.")
    intent_cache.clear()
    yield fake_llm
    intent_cache.clear()


async def _ask(stream: bool):
    trace = TraceRecorder("test", query=LAGOS_Q)
    with activate_trace(trace), routed_as("fast"):
        if not stream:
            return (await rp.rag_pipeline.process_query(LAGOS_Q, db=object()))["answer"], trace
        done = {}
        async for event in rp.rag_pipeline.process_query_stream(LAGOS_Q, db=object()):
            if event.get("type") == "done":
                done = event
        return done["full_response"], trace


@pytest.mark.asyncio
@pytest.mark.parametrize("stream", [False, True])
async def test_the_fast_path_drops_an_invented_office(fast, stream):
    answer, trace = await _ask(stream)
    assert "NVAC" not in answer and "biometrics instruction letter" in answer and "I left out a detail" in answer
    assert next(s for s in trace.steps if s["name"] == "name_guard")["removed"] == 1


@pytest.mark.asyncio
async def test_the_guard_can_be_switched_off(fast, monkeypatch):
    monkeypatch.setattr(settings, "NAME_GUARD", False)
    answer, trace = await _ask(False)
    assert "NVAC" in answer and not any(s["name"] == "name_guard" for s in trace.steps)
