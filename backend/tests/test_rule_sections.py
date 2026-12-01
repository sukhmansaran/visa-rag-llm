"""
M5.2b: rule sections by meaning (app/services/rule_sections.py) and how the rule engine uses them.

Embeddings are replaced by fixed vectors, so these tests need no Ollama and give the same result everywhere.
The accuracy itself was measured with the real embedding model (see the module docstring), not here.
"""

import json

import pytest

from app.core.config import settings
from app.services import rule_sections
from app.services.rule_engine import rule_engine
from app.services.rule_sections import SECTIONS, RuleSectionMatcher, SectionMatch, load_examples, vote

# Questions the keyword matching misses but the rules answer, and one they don't answer (labels file, examples)
TAL = "What is a TAL?"
CIVIL = "What TEER is a civil engineer?"
SIN = "How do I get a Social Insurance Number?"


def fake_matcher(answers, calls=None):
    """A matcher whose embedding of a question is the reference vector of the section `answers` names for it."""
    matcher = RuleSectionMatcher()
    axes = {section: i for i, section in enumerate(SECTIONS)}

    def one_hot(section):
        vector = [0.0] * len(SECTIONS)
        vector[axes[section]] = 1.0
        return vector

    examples = load_examples()

    async def embed(texts):
        if calls is not None:
            calls.append(len(texts))
        out = []
        for text in texts:
            question = text.removeprefix(rule_sections.PREFIX)
            known = next((e["section"] for e in examples if e["q"] == question), None)
            out.append(one_hot(known or answers.get(question, "none")))
        return out

    matcher._embed = embed
    return matcher


@pytest.fixture
def matching_on(monkeypatch):
    monkeypatch.setattr(settings, "RULE_SECTION_MATCHING", True)


def use(monkeypatch, matcher):
    monkeypatch.setattr(rule_sections, "rule_section_matcher", matcher)


# ---------------------------------------------------------------- the reference questions

def test_the_reference_questions_name_only_known_sections_and_cover_each():
    examples = load_examples()
    assert len(examples) == 100
    assert {e["section"] for e in examples} == set(SECTIONS)
    assert len({e["q"] for e in examples}) == len(examples)


def test_the_held_out_questions_are_not_in_the_app(tmp_path):
    """The labels file's held-out questions were measured once; the matcher must never have seen them."""
    from pathlib import Path

    labels = Path(__file__).parent / "data" / "rule_section_labels.json"
    if not labels.exists():
        pytest.skip("the labels file is kept out of the repository")
    held_out = {h["q"] for h in json.loads(labels.read_text(encoding="utf-8"))["holdout"]}
    assert not held_out & {e["q"] for e in load_examples()}


def test_an_unknown_section_in_the_file_is_refused(tmp_path):
    bad = tmp_path / "examples.json"
    bad.write_text(json.dumps({"examples": [{"q": "x", "section": "weather"}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="weather"):
        load_examples(bad)


# ---------------------------------------------------------------- the vote

def test_the_nearest_questions_vote_weighted_by_similarity():
    refs = [([1.0, 0.0], "pal"), ([0.9, 0.1], "pal"), ([0.0, 1.0], "funds"), ([0.1, 0.9], "funds"),
            ([0.2, 0.8], "funds")]
    match = vote([1.0, 0.05], refs, k=3)
    assert match.section == "pal" and match.share > 0.5 and match.nearest > 0.99
    assert vote([0.05, 1.0], refs, k=3).section == "funds"


# ---------------------------------------------------------------- the rule engine

@pytest.mark.asyncio
async def test_a_rewording_the_keywords_miss_gets_the_sections_facts(matching_on, monkeypatch):
    use(monkeypatch, fake_matcher({TAL: "pal"}))
    assert rule_engine.try_rule_answer("general", "canada", "student", query=TAL) is None
    facts, how = await rule_engine.rule_facts_with_method("general", "canada", "student", TAL)
    assert how == "meaning:pal" and "attestation letter (PAL/TAL)" in facts


@pytest.mark.asyncio
async def test_express_entry_facts_by_meaning_still_read_the_question(matching_on, monkeypatch):
    use(monkeypatch, fake_matcher({CIVIL: "express_entry"}))
    facts, how = await rule_engine.rule_facts_with_method("general", "canada", "student", CIVIL)
    assert how == "meaning:express_entry" and facts == rule_engine._express_entry_facts(CIVIL)


@pytest.mark.asyncio
async def test_none_means_no_facts(matching_on, monkeypatch):
    use(monkeypatch, fake_matcher({SIN: "none"}))
    assert await rule_engine.rule_facts_with_method("general", "canada", "student", SIN) == (None, None)


@pytest.mark.asyncio
async def test_a_section_without_a_majority_of_the_vote_gives_no_facts(matching_on, monkeypatch):
    """The full evaluation: "How long are the IELTS results valid?" won biometrics with 0.42 of the vote, and the
    model answered with the biometrics validity. A weak winner is not used."""
    question = "How long are the IELTS results valid?"
    matcher = RuleSectionMatcher()

    async def weak(text):
        return SectionMatch("biometrics", 0.42, 0.75)

    matcher.match = weak
    use(monkeypatch, matcher)
    assert await rule_engine.rule_facts_with_method("general", "canada", "student", question) == (None, None)

    async def strong(text):
        return SectionMatch("biometrics", rule_sections.MIN_SHARE, 0.75)

    matcher.match = strong
    facts, how = await rule_engine.rule_facts_with_method("general", "canada", "student", question)
    assert how == "meaning:biometrics" and facts == rule_engine.facts_for_section("biometrics")


@pytest.mark.asyncio
async def test_a_keyword_match_is_never_vetoed_or_replaced(matching_on, monkeypatch):
    question = "How many hours can I work off campus?"
    calls = []
    use(monkeypatch, fake_matcher({question: "none"}, calls))
    facts, how = await rule_engine.rule_facts_with_method("general", "canada", "student", question)
    assert how == "keyword" and facts == rule_engine.try_rule_answer("general", "canada", "student", query=question)
    assert calls == []                                       # the matcher isn't even asked


@pytest.mark.asyncio
async def test_language_by_meaning_without_scores_has_no_facts(matching_on, monkeypatch):
    """The rules hold a conversion, not a general language text: without scores there is nothing to give."""
    question = "Which English tests does IRCC accept?"
    use(monkeypatch, fake_matcher({question: "language"}))
    assert await rule_engine.rule_facts("general", "canada", "student", question) is None


@pytest.mark.parametrize("section", [s for s in SECTIONS if s not in ("none", "language")])
def test_every_section_but_language_has_a_fact_block(section):
    facts = rule_engine.facts_for_section(section, "question")
    assert facts and facts.startswith("OFFICIAL IRCC REGULATORY FACTS")


# ---------------------------------------------------------------- off and unavailable

@pytest.mark.asyncio
async def test_switched_off_it_asks_nothing(monkeypatch):
    monkeypatch.setattr(settings, "RULE_SECTION_MATCHING", False)
    calls = []
    use(monkeypatch, fake_matcher({TAL: "pal"}, calls))
    assert await rule_engine.rule_facts("general", "canada", "student", TAL) is None
    assert calls == []


@pytest.mark.asyncio
async def test_when_ollama_is_down_the_keywords_stand_alone_and_it_waits_before_retrying(matching_on, monkeypatch):
    from app.core.exceptions import AIServiceUnavailableError

    matcher = RuleSectionMatcher()
    attempts = []

    async def down(texts):
        attempts.append(1)
        raise AIServiceUnavailableError("Ollama down", details={"reason": "embedding_unreachable"})

    matcher._embed = down
    use(monkeypatch, matcher)
    assert await rule_engine.rule_facts("general", "canada", "student", TAL) is None
    assert await matcher.match(TAL) is None
    assert len(attempts) == 1                                # the second question didn't knock on Ollama again


@pytest.mark.asyncio
async def test_the_references_are_embedded_once(matching_on):
    calls = []
    matcher = fake_matcher({TAL: "pal", CIVIL: "express_entry"}, calls)
    assert (await matcher.match(TAL)).section == "pal"
    assert (await matcher.match(CIVIL)).section == "express_entry"
    assert calls == [100, 1, 1]                              # 100 references, then one vector per question
    assert (await matcher.match(TAL)).section == "pal"
    assert calls == [100, 1, 1]                              # asked again (the route step): remembered, not re-embedded


@pytest.mark.asyncio
async def test_the_router_counts_facts_found_by_meaning(matching_on, monkeypatch):
    from app.services import router

    use(monkeypatch, fake_matcher({TAL: "pal"}))
    plan = await router.route(TAL)
    assert "rules" in plan.tools


def test_the_shared_matcher_works_on_a_new_event_loop_each_time(monkeypatch):
    """Celery tasks and tests each run on a fresh loop: a lock bound to the first loop would raise on the next."""
    import asyncio

    monkeypatch.setattr(settings, "RULE_SECTION_MATCHING", True)
    matcher = fake_matcher({TAL: "pal", CIVIL: "express_entry"})

    async def several_at_once():  # the lock is contended while the references are embedded
        return [m.section for m in await asyncio.gather(matcher.match(TAL), matcher.match(CIVIL))]

    assert asyncio.run(several_at_once()) == ["pal", "express_entry"]
    matcher._references = None            # e.g. the embedding model changed: the next loop embeds again, contended
    assert asyncio.run(several_at_once()) == ["pal", "express_entry"]


def test_matching_works_right_after_the_machine_boots(monkeypatch):
    """monotonic() starts near 0 at boot: a fresh matcher must not think it just failed."""
    import asyncio

    monkeypatch.setattr(settings, "RULE_SECTION_MATCHING", True)
    monkeypatch.setattr(rule_sections.time, "monotonic", lambda: 5.0)
    assert asyncio.run(fake_matcher({TAL: "pal"}).match(TAL)).section == "pal"


@pytest.mark.asyncio
async def test_warming_embeds_the_references_and_never_raises(matching_on):
    calls = []
    matcher = fake_matcher({}, calls)
    assert await matcher.warm() is True and calls == [100]
    assert (await matcher.match(TAL)) is not None and calls == [100, 1]     # not embedded again

    async def down(texts):
        raise RuntimeError("Ollama down")

    broken = RuleSectionMatcher()
    broken._embed = down
    assert await broken.warm() is False


def test_section_match_is_plain_data():
    assert SectionMatch("pal", 0.8, 0.9) == SectionMatch("pal", 0.8, 0.9)


@pytest.mark.asyncio
async def test_a_new_vote_floor_starts_a_new_verified_answer_cache(monkeypatch):
    """Answers stored under one floor were built with different rule facts: they must not be served under another."""
    from app.services import verified_cache
    from app.services.vector_store import vector_store

    async def kb():
        return "kb"

    monkeypatch.setattr(vector_store, "content_version", kb)
    before = (await verified_cache.versions())["rule_sections"]
    monkeypatch.setattr(rule_sections, "MIN_SHARE", 0.6)
    assert (await verified_cache.versions())["rule_sections"] != before
