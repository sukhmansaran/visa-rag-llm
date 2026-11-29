"""
A stand-in for Ollama, for the end-to-end run (no model, no GPU, no download). Standard library only.

The real backend talks to it through OLLAMA_BASE_URL exactly as it talks to Ollama, so every line of the app runs as
in production: retrieval, the evidence check, the guards, streaming, the job queue. Only the words come from here,
and they are built from what the backend sent, so the checks downstream still have something real to check:

  /api/tags          the pinned model names
  /api/embeddings    a deterministic bag-of-words vector (shared words give a high cosine similarity)
  /api/chat          structured calls (Ollama `format` = a JSON schema): answered by the schema's title
                     (MonitorVerdict, EvidenceAnswer, Entailment, SubQuestions, Rewrite); a valid default otherwise.
                     Plain answers (whole or streamed): the first sentence of [Source 1] in the context, cited.

Every request and reply is appended to the JSON-lines log given with --log, for debugging a failed run.
Usage: python e2e/fake_ollama.py --port 11555 --log e2e_artifacts/fake_ollama.jsonl
"""

import argparse
import hashlib
import json
import math
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DIMENSIONS = 768
MODELS = ["llama3.2:3b", "qwen3:4b", "nomic-embed-text:latest"]
STOP = set("a an and are as at be by can do for from has have how i if in is it my of on or that the this to was what "
           "when where which who will with you your".split())
_LOG_LOCK = threading.Lock()
LOG_PATH = None


def log(entry: dict) -> None:
    if not LOG_PATH:
        return
    with _LOG_LOCK, open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": round(time.time(), 3), **entry}, ensure_ascii=False) + "\n")


# --- embeddings ---------------------------------------------------------------------------------------------------

def _words(text: str) -> list:
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in STOP]


def embed(text: str) -> list:
    vector = [0.0] * DIMENSIONS
    for word in _words(text):
        slot = int(hashlib.sha1(word.encode()).hexdigest()[:8], 16) % DIMENSIONS
        vector[slot] += 1.0
    norm = math.sqrt(sum(v * v for v in vector))
    if not norm:
        vector[0], norm = 1.0, 1.0
    return [v / norm for v in vector]


# --- answers built from the context --------------------------------------------------------------------------------

# A source block starts its own line: "[Source 2] (Tier 1 - title)". The prompt's own example ("cite ... e.g.
# [Source 1]") is mid-line and must not count (it did on the first run, and became the answer).
_SOURCE = re.compile(r"^\[Source (\d+)\] \([^\n]*\n(.*?)(?=^\[Source \d+\] \(|^URL:|^===|\Z)", re.S | re.M)


def _sentences(text: str, min_words: int = 6) -> list:
    out = []
    for sentence in re.split(r"(?<=[.!?])\s+", " ".join(text.split())):
        sentence = sentence.strip(" *-")
        if len(sentence.split()) >= min_words and re.search(r"[A-Za-z]", sentence):
            out.append(sentence)
    return out


def best_sentences(conversation: str, question: str) -> list:
    """[(overlap, source number, sentence)], best match to the question first: what a model would quote. Sentences
    of the official rules (Source 0) rank after the pages at equal overlap."""
    asked = set(_words(question))
    found = []
    for number, body in _SOURCE.findall(conversation):
        for position, sentence in enumerate(_sentences(body)):
            overlap = len(asked & set(_words(sentence)))
            found.append((overlap, int(number), position, sentence))
    found.sort(key=lambda s: (-s[0], s[1] == 0, s[1], s[2]))
    return [(o, n, s) for o, n, _, s in found]


def plain_answer(conversation: str, question: str) -> str:
    cited = [c for c in best_sentences(conversation, question) if c[1] > 0 and c[0] > 0]
    if not cited:
        return ("The official sources I have don't cover this. Check canada.ca or ask a licensed immigration "
                "consultant (RCIC).")
    _, number, sentence = cited[0]
    return f"{sentence} [Source {number}]"


def sop_draft(prompt: str) -> str:
    """A short statement of purpose naming the school and program from the sop_draft prompt."""
    # The prompt's bullet lines ("- University: ...", "- Program: ..."), not its "**Target Program:**" heading
    university = re.search(r"^\s*-\s*University:\s*(.+)$", prompt, re.M)
    program = re.search(r"^\s*-\s*Program:\s*(.+)$", prompt, re.M)
    school = university.group(1).strip() if university else "the university"
    course = program.group(1).strip() if program else "the program"
    # sop_generator.py refuses a draft under 300 words (and retries once), so this one is a realistic length
    paragraphs = [
        f"I am applying to the {course} program at {school} because it matches the work I want to do and the "
        "skills I want to build over the next few years. This statement explains my background, why I chose this "
        "program and this school, and what I plan to do after I graduate.",
        "During my undergraduate studies I built a strong base in the core subjects this program develops. I took "
        "every course I could in the area, completed a final-year project that applied those ideas to a real "
        "problem, and learned how much I still had to learn. My grades improved each year as I found the parts of "
        "the field I enjoy most.",
        "After graduating I worked for two years, which showed me where my knowledge stops. I worked with "
        "experienced engineers, took responsibility for small projects, and saw how the problems taught in "
        "class appear in practice. That experience is the main reason I want to return to study now.",
        f"I chose {school} because of the depth of its courses and the chance to learn from people doing current "
        f"work in this area. The structure of the {course} program, with its mix of coursework and a project, fits "
        "the way I learn best, and it would let me focus on the problems I care about.",
        "I have planned how to pay for my studies and living costs, and my family supports this step. I understand "
        "the conditions of a study permit and I intend to follow them throughout my program.",
        f"After completing the {course} program, I plan to return home and apply what I learned in my field. The "
        "skills from this program are in demand there, and I want to use them to grow in my career and help the "
        "people I work with. Thank you for considering my application.",
    ]
    return "\n\n".join(paragraphs)


def _last_user(messages: list) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return message.get("content") or ""
    return ""


def _question(text: str) -> str:
    """The question inside a prompt template ("User Question: ...", "Question: ..."), else the last line."""
    match = re.search(r"(?:User Question|Question|Follow-up|Message):\s*(.+)", text)
    if match:
        return match.group(1).strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else text.strip()


def structured(title: str, schema: dict, messages: list, conversation: str) -> dict:
    if title == "MonitorVerdict":
        return {"category": "immigration", "confidence": 0.97}
    if title == "Entailment":
        return {"supported": "yes", "reason": "The passage states it."}
    if title == "SubQuestions":
        return {"sub_questions": [_question(_last_user(messages))]}
    if title == "Rewrite":
        return {"question": _question(_last_user(messages))}
    if title == "EvidenceAnswer":
        cited = [c for c in best_sentences(conversation, _question(_last_user(messages))) if c[0] > 0]
        if not cited:
            return {"not_covered": True, "answer": "", "evidence_quote": "", "source_number": -1}
        _, number, sentence = cited[0]
        return {"not_covered": False, "answer": sentence, "evidence_quote": sentence, "source_number": number}
    return _default(schema)


def _default(schema: dict) -> dict:
    """A minimal instance of an object schema: each required property at its first allowed value."""
    out = {}
    for name in schema.get("required", []):
        prop = schema.get("properties", {}).get(name, {})
        if "enum" in prop:
            out[name] = prop["enum"][0]
        elif prop.get("type") == "boolean":
            out[name] = False
        elif prop.get("type") in ("number", "integer"):
            out[name] = prop.get("minimum", 0)
        elif prop.get("type") == "array":
            out[name] = []
        else:
            out[name] = ""
    return out


# --- HTTP -----------------------------------------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # requests go to the JSON-lines log instead
        pass

    def _json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/tags"):
            self._json({"models": [{"name": m, "model": m, "digest": hashlib.sha256(m.encode()).hexdigest(),
                                    "size": 1} for m in MODELS]})
        elif self.path in ("/", "/api/version"):
            self._json({"version": "e2e-fake"})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        try:
            request = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            return self._json({"error": "bad json"}, 400)

        if self.path.startswith("/api/embed"):
            text = request.get("prompt") or request.get("input") or ""
            if isinstance(text, list):
                vectors = [embed(t) for t in text]
                log({"api": "embed", "n": len(text)})
                return self._json({"embeddings": vectors})
            log({"api": "embeddings", "text": text[:120]})
            return self._json({"embedding": embed(text)})

        if not self.path.startswith("/api/chat"):
            return self._json({"error": "not found"}, 404)

        messages = request.get("messages") or []
        conversation = "\n".join(str(m.get("content") or "") for m in messages)
        schema = request.get("format") if isinstance(request.get("format"), dict) else None
        if schema:
            title = schema.get("title", "")
            content = json.dumps(structured(title, schema, messages, conversation))
            kind = f"structured:{title}"
        elif re.search(r"Write (?:a|the) Statement of Purpose", _last_user(messages)):  # sop_draft@1 and @2
            content, kind = sop_draft(_last_user(messages)), "sop"
        else:
            content, kind = plain_answer(conversation, _question(_last_user(messages))), "answer"
        log({"api": "chat", "kind": kind, "model": request.get("model"), "stream": bool(request.get("stream")),
             "question": _question(_last_user(messages))[:160], "reply": content[:240]})

        timings = {"prompt_eval_count": max(1, len(conversation) // 4), "eval_count": max(1, len(content) // 4),
                   "prompt_eval_duration": 1_000_000, "eval_duration": 1_000_000, "total_duration": 2_000_000}
        if not request.get("stream"):
            return self._json({"model": request.get("model"), "message": {"role": "assistant", "content": content},
                               "done": True, **timings})

        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()

        def chunk(obj: dict) -> None:
            data = (json.dumps(obj) + "\n").encode()
            self.wfile.write(f"{len(data):x}\r\n".encode() + data + b"\r\n")
            self.wfile.flush()

        for piece in re.findall(r"\S+\s*", content):
            chunk({"model": request.get("model"), "message": {"role": "assistant", "content": piece}, "done": False})
            time.sleep(0.01)  # streamed like a model, so the page's live rendering is exercised
        chunk({"model": request.get("model"), "message": {"role": "assistant", "content": ""}, "done": True, **timings})
        self.wfile.write(b"0\r\n\r\n")


def main() -> None:
    global LOG_PATH
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=11555)
    parser.add_argument("--log", default="")
    args = parser.parse_args()
    LOG_PATH = args.log or None
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"fake ollama listening on http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
