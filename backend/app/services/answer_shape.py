"""
Code checks on the shape of a fast-path answer (M8.5).

The 3B answer model sometimes copies the context's framing instead of answering: a whole reply of "[Source 1]"
("Which IELTS test version is accepted for Express Entry?", 3/3 in the 2026-11-16 full evaluation), or a header line
"[Source 1] (Tier 1 - Work off campus as an international student - Canada.ca)" before the answer.

- strip_echoed_framing() removes lines that are the context's own framing (prepare_context in retrieval.py:
  "[Source N] (Tier T - title)" and "URL: ... (Retrieved: ...)"). They state nothing; inline [Source N] citations
  stay.
- is_hollow() says when what is left is no answer: fewer than MIN_WORDS words once citations are taken out. The
  pipeline then asks the model once more (RETRY_NUDGE); a second hollow reply becomes HOLLOW_FALLBACK, so the user
  is never shown a bare citation as if it were an answer.
"""

import re

_FRAMING_LINE = re.compile(
    r"^[ \t*>-]*(?:\[Source \d+\]\s*\(Tier [^\n]*\)|URL:\s*\S+\s*\(Retrieved:[^\n]*\))[ \t*]*$",
    re.MULTILINE,
)
_CITATION = re.compile(r"\[(?:Source|Sources)\s*[\d, ]+\]")
MIN_WORDS = 4

RETRY_NUDGE = (
    "\n\nYour previous reply had no answer text, only a citation. Answer the question in one to three full "
    "sentences from the sources, citing them, or say the official sources you have don't cover it."
)
HOLLOW_FALLBACK = (
    "I couldn't write an answer to this from the official sources I was given. Check the IRCC website "
    "(canada.ca) or ask a licensed immigration consultant (RCIC)."
)


def strip_echoed_framing(answer: str) -> str:
    if not answer:
        return answer
    cleaned = _FRAMING_LINE.sub("", answer)
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


REPEAT_MIN_WORDS = 6


def _same_text(block: str) -> str:
    return " ".join(_CITATION.sub(" ", block).lower().split()).strip(" -*.")


def drop_repeats(answer: str) -> tuple:
    """(answer, blocks removed): a paragraph or bullet that repeats an earlier one word for word (case, spacing and
    citations aside) is removed; the model sometimes writes the same sentence twice (the Lagos VAC answer of
    2026-11-16). Blocks under REPEAT_MIN_WORDS words are left alone."""
    if not answer:
        return answer, 0
    seen, kept, removed = set(), [], 0
    for block in re.split(r"(\n\s*\n|\n(?=\s*[-*] ))", answer):
        key = _same_text(block)
        if key and len(key.split()) >= REPEAT_MIN_WORDS:
            if key in seen:
                removed += 1
                if kept and not kept[-1].strip():
                    kept.pop()  # its separator goes with it
                continue
            seen.add(key)
        kept.append(block)
    if not removed:
        return answer, 0
    return re.sub(r"\n{3,}", "\n\n", "".join(kept)).strip(), removed


def is_hollow(answer: str) -> bool:
    # a word: a whitespace-separated token with a letter of any script in it (numbers alone are not an answer)
    words = [t for t in _CITATION.sub(" ", answer or "").split() if any(ch.isalpha() for ch in t)]
    return len(words) < MIN_WORDS
