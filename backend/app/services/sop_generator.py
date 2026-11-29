"""
Statement of purpose drafts (M6.4, rewritten 2026-11-29).

The student fills in what the statement should say (level, field, experience, research, achievements, goals, why
this program, why Canada, ties to home); the model writes plain paragraphs from those details **only**. Where the
statement needs a fact that wasn't given, it writes a [bracketed placeholder] for the student to fill in, never an
invented project, employer, award or number: the draft goes to a school and, with a study permit application, to
an immigration officer.

Before: the prompt asked for "specific examples and achievements" while giving the model none (so it invented them),
asked for named sections (so it wrote "**Introduction**" headings in Markdown, shown raw in the editor), and added
IRCC passages from retrieval as "program information" (immigration pages say nothing about a program).

  stream_sop()    the draft as it is written: ("chunk", text) events, ("restart", reason) when a stub is retried,
                  then ("done", cleaned draft). The SOP page shows the words as they come.
  generate_sop()  the same, collected (the non-streaming endpoint and the mobile API).
  clean_sop()     no title, headings, bold or bullets in the stored draft; [placeholders] stay.
"""

import logging
import re
from contextlib import aclosing
from typing import Any, AsyncIterator, Dict, Optional, Tuple

from app.models.profile import Profile
from app.services.llm import llm_service  # Ollama-backed LLM service
from app.services.prompt_registry import get_prompt

logger = logging.getLogger(__name__)

SOP_MAX_TOKENS = 1400     # ~900 words: a full statement of purpose; ~4-5 minutes at worst on this CPU
SOP_MIN_WORDS = 300       # anything shorter is a stub, not an SOP
SOP_TEMPERATURE = 0.5     # some variety in wording, without the stubs seen at 0.7
SOP_MAX_ATTEMPTS = 2

NOT_GIVEN = "(not given)"

# What a statement for each level of program emphasises, and its length. Keys: the profile's education_level
# values ("Bachelors", "Masters", "PhD", "Diploma"), lowercased.
LEVELS: Dict[str, Dict[str, Any]] = {
    "diploma": {
        "label": "College diploma or certificate", "max_words": 600,
        "focus": "the practical skills the student wants, the job they are preparing for, and why this program "
                 "is the right next step after their education and work so far",
    },
    "bachelors": {
        "label": "Bachelor's degree", "max_words": 700,
        "focus": "the student's school record, the subjects and activities that led them to this field, and what "
                 "they want to learn",
    },
    "masters": {
        "label": "Master's degree", "max_words": 800,
        "focus": "the student's degree and work experience, the specific knowledge and skills this program adds, "
                 "and the career goal it leads to",
    },
    "phd": {
        "label": "Doctorate (PhD)", "max_words": 900,
        "focus": "the student's research experience and publications, the questions they want to research and how, "
                 "and why this program and its research areas fit",
    },
}
DEFAULT_LEVEL = "masters"

# The student's own details, as the request and the stored draft name them (all optional free text)
DETAIL_FIELDS = ("field", "background", "experience", "research", "achievements", "goals", "why_program",
                 "why_canada", "home_ties", "additional_info")


class SOPGenerationError(Exception):
    """The model did not produce a usable SOP draft."""


def level_key(level: Optional[str]) -> str:
    key = (level or "").strip().lower().replace("'", "").replace("’", "")
    aliases = {"bachelor": "bachelors", "master": "masters", "doctorate": "phd", "certificate": "diploma",
               "postgraduate certificate": "diploma", "pg diploma": "diploma"}
    key = aliases.get(key, key)
    return key if key in LEVELS else DEFAULT_LEVEL


def draft_title(level: Optional[str], program: str, university: str) -> str:
    """The name of a draft in the list: "Master's degree · Computer Science · University of Toronto"."""
    return " · ".join(p for p in (LEVELS[level_key(level)]["label"], program.strip(), university.strip()) if p)[:300]


def _text(value: Any) -> str:
    value = " ".join(str(value).split()) if value not in (None, "") else ""
    return value or NOT_GIVEN


def _format_test_scores(test_scores: Optional[dict]) -> str:
    if not test_scores:
        return NOT_GIVEN
    formatted = []
    for test_name, scores in test_scores.items():
        if isinstance(scores, dict):
            formatted.append(f"{test_name.upper()}: " + ", ".join(f"{k.title()}: {v}" for k, v in scores.items()))
        else:
            formatted.append(f"{test_name.upper()}: {scores}")
    return " | ".join(formatted) if formatted else NOT_GIVEN


def _background(given: Optional[str]) -> str:
    """The student's own words only. Not the profile's education_level: onboarding stores the level of the program
    they're *applying to* there, and a draft read it as their finished degree ("I completed my master's degree")."""
    return _text(given)


def _experience(profile: Profile, given: Optional[str]) -> str:
    if given and given.strip():
        return _text(given)
    years = profile.work_experience
    return f"{years} years (no details given)" if years else NOT_GIVEN


def render_prompts(profile: Profile, university: str, program: str, level: Optional[str],
                   details: Dict[str, Optional[str]]) -> Tuple[str, str]:
    """(system, user) prompts. Prompt text: app/prompts/sop_draft.yaml (M0.12)."""
    spec = LEVELS[level_key(level or profile.education_level)]
    return get_prompt("sop_draft").render(
        level=spec["label"],
        max_words=str(spec["max_words"]),
        level_focus=spec["focus"],
        university=_text(university),
        program=_text(program),
        field=_text(details.get("field") or profile.field_of_study),
        background=_background(details.get("background")),
        gpa=_text(profile.gpa),
        test_scores=_format_test_scores(profile.test_scores),
        experience=_experience(profile, details.get("experience")),
        research=_text(details.get("research")),
        achievements=_text(details.get("achievements")),
        goals=_text(details.get("goals")),
        why_program=_text(details.get("why_program")),
        why_canada=_text(details.get("why_canada")),
        home_ties=_text(details.get("home_ties")),
        additional_info=_text(details.get("additional_info")),
    )


_TITLE = re.compile(r"^\s*(statement of purpose|sop|personal statement)\s*:?\s*$", re.I)
_SMALL_WORDS = {"and", "of", "the", "for", "to", "in", "a", "an", "my", "at", "on", "with", "&"}


def _is_heading(line: str) -> bool:
    """"## Goals", "**Introduction**", "__Why Canada__", or a short Title Case line ending in ":" ("Career Goals:").
    A sentence ending in ":" ("I have three goals:") is not one: its words aren't capitalized."""
    if re.match(r"^#{1,6}\s+\S", line):
        return True
    if re.fullmatch(r"(\*\*|__)[^*_]{1,80}\1:?", line):
        return True
    if line.endswith(":"):
        words = line[:-1].split()
        return 0 < len(words) <= 6 and all(w[0].isupper() or w.lower() in _SMALL_WORDS for w in words)
    return False


def clean_sop(text: str) -> str:
    """Plain paragraphs: no title line, no heading lines ("## Goals", "**Introduction**", "Career Goals:"), no
    bold or italic markers, no bullet markers. [Placeholders] and the words themselves are kept."""
    paragraphs, current = [], []
    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        unwrapped = line.strip("*_# ").rstrip(":")
        if _TITLE.match(unwrapped) or _is_heading(line):
            if current:
                paragraphs.append(" ".join(current))
                current = []
            continue
        line = re.sub(r"^([-*•]|\d+[.)])\s+", "", line)             # bullet markers
        line = re.sub(r"(\*\*|__)(.+?)\1", r"\2", line)              # bold
        line = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\1", line)  # italic
        current.append(line)
    if current:
        paragraphs.append(" ".join(current))
    return "\n\n".join(p for p in paragraphs if p.strip())


async def stream_sop(profile: Profile, university: str, program: str, level: Optional[str] = None,
                     details: Optional[Dict[str, Optional[str]]] = None) -> AsyncIterator[Tuple[str, str]]:
    """The draft as the model writes it: ("chunk", text)...; ("restart", reason) before a retry of a stub; finally
    ("done", cleaned draft). Raises SOPGenerationError when every attempt is a stub."""
    system_prompt, user_prompt = render_prompts(profile, university, program, level, details or {})
    words = 0
    # Streamed (no total-time limit), bounded, and checked: one run in the 2026-10-15 review returned a 26-word stub
    for attempt in range(1, SOP_MAX_ATTEMPTS + 1):
        if attempt > 1:
            yield "restart", "too_short"
        parts = []
        # aclosing: a reader that leaves mid-draft ends the model stream (and frees its slot) right away
        async with aclosing(llm_service.generate_answer_stream(
            system_prompt=system_prompt, user_prompt=user_prompt, context="",
            temperature=SOP_TEMPERATURE, max_tokens=SOP_MAX_TOKENS, role="sop",
        )) as stream:
            async for chunk in stream:
                parts.append(chunk)
                yield "chunk", chunk
        draft = clean_sop("".join(parts))
        words = len(draft.split())
        if words >= SOP_MIN_WORDS:
            yield "done", draft
            return
        logger.warning(f"[SOP] attempt {attempt} produced only {words} words (minimum {SOP_MIN_WORDS})")
    raise SOPGenerationError(f"The SOP draft was too short ({words} words) after {SOP_MAX_ATTEMPTS} attempts.")


async def generate_sop(profile: Profile, university: str, program: str, additional_info: Optional[str] = None,
                       level: Optional[str] = None, details: Optional[Dict[str, Optional[str]]] = None) -> str:
    """The finished, cleaned draft (stream_sop collected)."""
    merged = dict(details or {})
    if additional_info and not merged.get("additional_info"):
        merged["additional_info"] = additional_info
    async for kind, value in stream_sop(profile, university, program, level, merged):
        if kind == "done":
            return value
    raise SOPGenerationError("The SOP draft was not completed.")
