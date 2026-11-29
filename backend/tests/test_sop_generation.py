"""
SOP drafts (app/services/sop_generator.py): the prompt carries only the student's details, a missing detail is marked
"(not given)" (the model writes a [placeholder] for it), the stored draft is plain paragraphs, and a stub is retried.
No model: llm_service.generate_answer_stream is replaced by a scripted stream.
"""

from unittest.mock import patch

import pytest

from app.models.profile import Profile
from app.services.sop_generator import (
    NOT_GIVEN,
    SOPGenerationError,
    clean_sop,
    draft_title,
    generate_sop,
    level_key,
    render_prompts,
    stream_sop,
)

FULL_SOP = "\n\n".join(["I want to build safer software. " * 12] * 6)  # 6 paragraphs, 360 words


def _profile(**fields) -> Profile:
    return Profile(user_id=1, **fields)


def _stream(*replies):
    """A stand-in for llm_service.generate_answer_stream: each call streams the next reply in a few chunks."""
    calls = {"n": 0}

    async def fake(**_kwargs):
        reply = replies[min(calls["n"], len(replies) - 1)]
        calls["n"] += 1
        for start in range(0, len(reply), 50):
            yield reply[start:start + 50]

    return fake, calls


# ---------------------------------------------------------------- what the prompt says

def test_prompt_carries_the_students_details_and_marks_missing_ones():
    system, user = render_prompts(
        _profile(education_level="Masters", gpa=8.2), "University of Toronto", "MEng ECE", None,
        {"experience": "2 years as a backend developer at a fintech startup", "goals": "Build payment systems"})

    assert "- Work experience: 2 years as a backend developer at a fintech startup" in user
    assert "- Career goals: Build payment systems" in user
    assert f"- Research and publications: {NOT_GIVEN}" in user
    assert f"- Why Canada: {NOT_GIVEN}" in user
    assert "Master's degree" in system and "Never invent" in system and "square brackets" in system


def test_the_profile_fills_in_what_the_form_left_empty():
    _, user = render_prompts(_profile(education_level="Masters", field_of_study="Physics", work_experience=3),
                             "UBC", "MSc Physics", None, {})

    assert "- Work experience: 3 years (no details given)" in user
    assert "- Field or industry they are aiming for: Physics" in user
    assert "- Level: Master's degree" in user
    # The profile's level is the program applied to, not a finished degree: a draft once said "I completed my
    # master's degree" from it. Education so far comes only from the student's own words.
    assert f"- Education so far: {NOT_GIVEN}" in user


@pytest.mark.parametrize("level,label,focus", [
    ("PhD", "Doctorate (PhD)", "research experience"),
    ("Diploma", "College diploma or certificate", "practical skills"),
    ("Bachelors", "Bachelor's degree", "school record"),
])
def test_each_level_gets_its_own_emphasis(level, label, focus):
    system, user = render_prompts(_profile(), "Seneca", "Program", level, {})
    assert f"- Level: {label}" in user and focus in system


def test_level_names_from_the_profile_and_the_form_are_understood():
    assert level_key("bachelor") == level_key("Bachelors") == "bachelors"
    assert level_key("PhD") == level_key("doctorate") == "phd"
    assert level_key(None) == level_key("something else") == "masters"


def test_a_draft_is_named_for_the_list():
    assert draft_title("PhD", " Computer Science ", "McGill") == "Doctorate (PhD) · Computer Science · McGill"


# ---------------------------------------------------------------- the stored draft is plain paragraphs

def test_headings_bold_and_bullets_are_removed_and_the_words_kept():
    raw = ("**Statement of Purpose**\n\n**Introduction**\n\nI want to study **machine learning** at *McGill*.\n\n"
           "## Career Goals\n- Build tools for clinics.\n- Return home to [Name your city].\n\nCareer Goals:\n"
           "I have three goals: learn, build and teach.")
    assert clean_sop(raw) == (
        "I want to study machine learning at McGill.\n\n"
        "Build tools for clinics. Return home to [Name your city].\n\n"
        "I have three goals: learn, build and teach.")


def test_a_sentence_ending_in_a_colon_is_not_taken_for_a_heading():
    assert clean_sop("My plan has three steps:\nFirst, finish the degree.") == \
        "My plan has three steps: First, finish the degree."


# ---------------------------------------------------------------- streaming and retries

@pytest.mark.asyncio
async def test_the_draft_streams_then_arrives_cleaned():
    fake, _ = _stream("**Introduction**\n\n" + FULL_SOP)
    with patch("app.services.sop_generator.llm_service.generate_answer_stream", fake):
        events = [e async for e in stream_sop(_profile(), "UBC", "MSc", "Masters", {})]

    chunks = "".join(v for k, v in events if k == "chunk")
    assert chunks.startswith("**Introduction**")            # shown as written...
    assert events[-1][0] == "done" and "Introduction" not in events[-1][1]   # ...stored clean


@pytest.mark.asyncio
async def test_a_stub_is_retried_once_with_a_restart_event():
    fake, calls = _stream("Too short.", FULL_SOP)
    with patch("app.services.sop_generator.llm_service.generate_answer_stream", fake):
        kinds = [k async for k, _ in stream_sop(_profile(), "UBC", "MSc", "Masters", {})]

    assert calls["n"] == 2 and "restart" in kinds and kinds[-1] == "done"


@pytest.mark.asyncio
async def test_two_stubs_fail_clearly():
    fake, _ = _stream("Too short.")
    with patch("app.services.sop_generator.llm_service.generate_answer_stream", fake):
        with pytest.raises(SOPGenerationError, match="too short"):
            await generate_sop(_profile(), "UBC", "MSc")


@pytest.mark.asyncio
async def test_generate_sop_returns_the_cleaned_draft_and_keeps_additional_info():
    fake, _ = _stream(FULL_SOP)
    seen = {}

    async def spy(**kwargs):
        seen.update(kwargs)
        async for chunk in fake(**kwargs):
            yield chunk

    with patch("app.services.sop_generator.llm_service.generate_answer_stream", spy):
        draft = await generate_sop(_profile(), "UBC", "MSc", additional_info="I volunteer at a clinic")

    assert len(draft.split()) >= 300
    assert "- Anything else: I volunteer at a clinic" in seen["user_prompt"]
