"""
Names the sources don't state (M8.6).

The fast path's answer has no evidence step, and the amount guard checks only money. Asked "Where is the nearest
visa application centre to give my biometrics in Lagos?", with no source naming one, llama3.2:3b wrote "the Nigerian
Visa Application Centre (NVAC) in Lagos, Nigeria" and "the address ... for the NVAC on the official website": an
office that the sources never mention, stated as fact.

Measured on 48 captured fast-path answers with the exact context each was given (114 sentences, 2026-11-16): word
overlap does not separate invented sentences from real ones (the invented "$1,225" fee shares every word with its
context; the correct "The SDS is no longer available" shares 75%). A name does: a capitalized word or acronym the
context and question don't contain flagged 3 sentences, all three stating something the sources don't (both Lagos
sentences, and "The Express Entry program is for skilled workers", true but from outside the sources), and no other.

  check(): a sentence that names something (a capitalized word that doesn't start the sentence, or an acronym) found
  in neither the context nor the question is removed, and the answer says a detail was left out.

Not flagged: the sentence's first word (always capitalized); words on ALWAYS_KNOWN; an acronym the sentence defines
from words the sources hold ("Visa Application Centre (VAC)"). Case is ignored when comparing, as are a plural or
possessive "s".
"""

import re
from typing import Set, Tuple

from app.services.amount_guard import drop_sentences

_NAME = re.compile(r"\b(?:[A-Z]{2,}s?|[A-Z][a-z]+(?:[A-Z][a-z]+)*)\b")
_WORD = re.compile(r"[A-Za-z]+")
_DEFINED = re.compile(r"((?:[A-Z][a-z]+\s+){1,6})\(([A-Z]{2,})\)")
_CITATION = re.compile(r"\[Sources?\s*[\d, ]+\]")
ALWAYS_KNOWN = frozenset({"canada", "canadian", "ircc", "rcic", "english", "french", "i"})

NOTE = ("I left out {what} that the official sources I was given don't mention. Check the IRCC website (canada.ca) "
        "or ask a licensed immigration consultant (RCIC).")
NOTHING_LEFT = ("The official sources I was given don't cover this. Check the IRCC website (canada.ca) or ask a "
                "licensed immigration consultant (RCIC).")


def _norm(word: str) -> str:
    word = word.lower()
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def _known_words(text: str) -> Set[str]:
    return {_norm(w) for w in _WORD.findall((text or "").replace("’", "'"))}


def unknown_names(sentence: str, known: Set[str]) -> Set[str]:
    sentence = _CITATION.sub(" ", sentence).strip(" -*•")
    defined = set()
    for words, acronym in _DEFINED.findall(sentence):
        initials = "".join(w[0] for w in words.split())[-len(acronym):].upper()
        if initials == acronym and all(_norm(w) in known for w in words.split()[-len(acronym):]):
            defined.add(acronym.lower())
    first = re.match(r"\W*(\w+)", sentence)
    names = set()
    for match in _NAME.finditer(sentence):
        word = match.group()
        if first and match.start() == first.start(1) and not word.isupper():
            continue  # the sentence's first word
        key = _norm(word)
        if key not in known and key not in ALWAYS_KNOWN and key not in defined:
            names.add(word)
    return names


def check(answer: str, context: str, question: str = "") -> Tuple[str, int]:
    """The answer without the sentences naming something the context and question don't, and how many went."""
    known = _known_words(context) | _known_words(question)
    if not answer or not unknown_names(answer.replace("\n", ". "), known):
        return answer, 0
    text, removed = drop_sentences(answer, lambda s: bool(unknown_names(s, known)))
    if not removed:
        return answer, 0
    if not text:
        return NOTHING_LEFT, removed
    return f"{text}\n\n{NOTE.format(what='a detail' if removed == 1 else 'some details')}", removed
