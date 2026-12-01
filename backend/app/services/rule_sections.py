"""
Which rules-file section answers a question, by meaning (M5.2b).

The rule engine matches sections by keyword. That misses rewordings ("What is a TAL?", "What TEER is a civil
engineer?") and withholds the owner's verified facts. This matcher finds the question's 5 nearest reference questions
(app/data/rule_section_examples.json: 100 questions labelled before it was written) with the knowledge base's own
embedding model, and lets them vote, weighted by similarity. A section can be "none": the rules don't answer it.

It only fills in when the keywords find nothing (rule_engine.rule_facts), and only with a majority of the vote
(MIN_SHARE). Leave-one-out on the 100 examples: 83/100 right against 70 for keywords alone. Before the floor was
added (after the full evaluation showed a wrong section confusing the model), the held-out questions were measured
once on 2026-11-30: 40/48 against 29/48; they were not measured again with the floor.
Letting it veto a keyword match did no better and withholds facts, so it never vetoes.

No model call and nothing leaves the machine: the embeddings come from the local Ollama. When they can't be had
(Ollama down), match() returns None and the keywords stand alone.
"""

import asyncio
import json
import logging
import math
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.core.config import settings
from app.core.loop_local import LoopLocal

logger = logging.getLogger(__name__)

EXAMPLES_PATH = Path(__file__).resolve().parent.parent / "data" / "rule_section_examples.json"
SECTIONS = ("funds", "off_campus_work", "pgwp", "pal", "checklist", "express_entry", "visitor", "biometrics",
            "language", "processing_times", "none")
NEIGHBOURS = 5
# A section is used only when it wins a majority of the weighted vote. Without a floor, "How long are the IELTS
# results valid?" got the biometrics facts (share 0.42), and the 3B model then answered with the wrong validity.
# Leave-one-out on the 100 examples: 83/100 right with it, against 86 without, but facts added to questions the
# rules don't answer 3 -> 1 and wrong sections 3 -> 2; a match withheld still leaves retrieval to answer.
MIN_SHARE = 0.5
PREFIX = "search_query: "        # nomic-embed-text's task prefix: 79/100 alone against 74 with none (examples, k=5)
RETRY_AFTER_SECONDS = 30.0       # after a failure, don't ask Ollama again for every question
RECENT_QUESTIONS = 256


@dataclass(frozen=True)
class SectionMatch:
    section: str                 # one of SECTIONS
    share: float                 # the winner's share of the similarity-weighted vote
    nearest: float               # similarity of the closest reference question


def load_examples(path: Optional[Path] = None) -> List[Dict[str, str]]:
    data = json.loads(Path(path or EXAMPLES_PATH).read_text(encoding="utf-8"))
    examples = data["examples"]
    unknown = {e["section"] for e in examples} - set(SECTIONS)
    if unknown:
        raise ValueError(f"rule_section_examples.json names unknown sections: {sorted(unknown)}")
    return examples


def _cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


def vote(query_vector: List[float], references: List[Tuple[List[float], str]], k: int = NEIGHBOURS) -> SectionMatch:
    """The k nearest references vote for their section, each with its similarity."""
    nearest = sorted(((_cosine(query_vector, vector), section) for vector, section in references), reverse=True)[:k]
    votes: Counter = Counter()
    for similarity, section in nearest:
        votes[section] += similarity
    section, weight = votes.most_common(1)[0]
    total = sum(votes.values())
    return SectionMatch(section, round(weight / total, 3) if total else 0.0, round(nearest[0][0], 3))


class RuleSectionMatcher:
    def __init__(self, path: Optional[Path] = None):
        self.path = path
        self._references: Optional[List[Tuple[List[float], str]]] = None
        self._model: Optional[str] = None
        self._failed_at: Optional[float] = None   # not 0.0: monotonic time starts near 0 at boot
        # One lock per event loop: the matcher is shared, and Celery tasks and tests each run on a fresh loop
        # (a lock bound to one loop raises when awaited on another). The vectors themselves are plain lists.
        self._locks: LoopLocal[asyncio.Lock] = LoopLocal()
        # A question is matched twice per answer (its rule facts, then the route step): remember recent results.
        # In this process's memory only, never stored.
        self._recent: "OrderedDict[str, SectionMatch]" = OrderedDict()

    async def _embed(self, texts: List[str]) -> List[List[float]]:
        from app.services.embeddings import embed_texts_batch
        return await embed_texts_batch(texts)

    async def _ensure_references(self) -> List[Tuple[List[float], str]]:
        model = settings.OLLAMA_EMBEDDING_MODEL
        if self._references is not None and self._model == model:
            return self._references
        async with self._locks.get_or_create(asyncio.Lock):
            if self._references is None or self._model != model:
                examples = load_examples(self.path)
                vectors = await self._embed([PREFIX + e["q"] for e in examples])
                self._references = list(zip(vectors, [e["section"] for e in examples]))
                self._model = model
                logger.info("Rule sections: %d reference questions embedded with %s", len(examples), model)
        return self._references

    async def warm(self) -> bool:
        """Embed the reference questions now (API startup, in the background), so the first question that needs
        them doesn't wait for 100 embeddings. Never raises; False when matching is off or Ollama can't be reached."""
        if not settings.RULE_SECTION_MATCHING:
            return False
        try:
            await self._ensure_references()
            return True
        except Exception as err:
            logger.warning("Rule sections: couldn't embed the reference questions at startup (%s); the first "
                           "question that needs them will try again", type(err).__name__)
            return False

    async def match(self, question: str) -> Optional[SectionMatch]:
        """The section that answers the question ("none" included), or None when matching is off or unavailable."""
        if not settings.RULE_SECTION_MATCHING or not (question or "").strip():
            return None
        if self._failed_at is not None and time.monotonic() - self._failed_at < RETRY_AFTER_SECONDS:
            return None
        text = question.strip()[:2000]
        key = f"{settings.OLLAMA_EMBEDDING_MODEL}\n{text}"
        if key in self._recent:
            self._recent.move_to_end(key)
            return self._recent[key]
        try:
            references = await self._ensure_references()
            [vector] = await self._embed([PREFIX + text])
        except Exception as err:  # Ollama down, timeout, bad reply: the keywords stand alone
            self._failed_at = time.monotonic()
            logger.warning("Rule sections: matching unavailable (%s); keyword matching only", type(err).__name__)
            return None
        match = vote(vector, references)
        self._recent[key] = match
        if len(self._recent) > RECENT_QUESTIONS:
            self._recent.popitem(last=False)
        return match


rule_section_matcher = RuleSectionMatcher()
