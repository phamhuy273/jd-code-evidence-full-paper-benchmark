"""Tools that decide from retrieved excerpts: by score alone, or by asking a language model."""

from math import fsum, hypot, isfinite

from . import Answer, Citation
from .bm25 import bm25_scores
from .chunking import Chunk, chunks
from .embedding import embed
from .llm import build_prompt, parse_answer
from ..operations import OPERATIONS


def _query(operation):
    return "The application " + OPERATIONS[operation].statement


def _all_chunks(files):
    return [chunk for path, (_, raw) in files.items() for chunk in chunks(path, raw)]


def _top(found, scores, limit):
    ranked = sorted(zip(found, scores, strict=True), key=lambda item: (-item[1], item[0].path, item[0].start_line))
    return ranked[:limit]


def _places(found):
    return tuple(Citation(*chunk[:3]) for chunk in found)


def _by_score(ranked, threshold):
    kept = [chunk for chunk, score in ranked if score >= threshold]
    return Answer(bool(kept), _places(kept), score=ranked[0][1] if ranked else None, retrieved=_places(c for c, _ in ranked))


class Bm25:
    def __init__(self, threshold, top_k=5):
        self.threshold, self.top_k = threshold, top_k

    def __call__(self, operation, files, run=0):
        found = _all_chunks(files)
        scores = bm25_scores(_query(operation), [chunk.text() for chunk in found])
        return _by_score(_top(found, scores, self.top_k), self.threshold)


class Embedding:
    def __init__(self, threshold=0.35, top_k=5, encode=embed, vectors=None):
        self.threshold, self.top_k, self.encode = threshold, top_k, encode
        self.vectors = {} if vectors is None else vectors

    def _vectors(self, texts):
        missing = [text for text in dict.fromkeys(texts) if text not in self.vectors]
        for first in range(0, len(missing), 32):
            batch = missing[first:first + 32]
            for text, values in zip(batch, self.encode(batch), strict=True):
                length = hypot(*values)
                if not length or not isfinite(length):
                    raise ValueError("Embedding vector has an invalid norm.")
                self.vectors[text] = tuple(value / length for value in values)
        return [self.vectors[text] for text in texts]

    def retrieve(self, operation, files):
        found = _all_chunks(files)
        query, *vectors = self._vectors([_query(operation), *(chunk.text() for chunk in found)])
        scores = [fsum(a * b for a, b in zip(query, vector, strict=True)) for vector in vectors]
        return _top(found, scores, self.top_k)

    def __call__(self, operation, files, run=0):
        return _by_score(self.retrieve(operation, files), self.threshold)


def _ask(model, operation, shown, prompt, run):
    """Let the model decide from these chunks."""
    log = []
    text = build_prompt(OPERATIONS[operation].statement, [chunk.text() for chunk in shown], prompt)
    decision, cited, problem = model.ask_until(text, lambda reply: parse_answer(reply, len(shown)), log, run)
    return Answer(None if decision is None else decision == "yes", _places(shown[i] for i in cited),
                  decision == "insufficient", None, problem, _places(shown), tuple(log))


class RetrievalLlm:
    """The model sees only the excerpts that the embedding search returns."""

    def __init__(self, model, search, prompt="neutral"):
        self.model, self.search, self.prompt = model, search, prompt

    def __call__(self, operation, files, run=0):
        shown = [chunk for chunk, _ in self.search.retrieve(operation, files)]
        return _ask(self.model, operation, shown, self.prompt, run)


class OracleLlm:
    """Diagnosis only: the model sees the labelled places, so a wrong answer cannot come from the search."""

    needs_places = True

    def __init__(self, model, size=50):
        self.model, self.size = model, size

    def __call__(self, operation, files, run=0, places=()):
        shown = {}
        for place in places:
            path, first, last = place["path"], place["start_line"], place["end_line"]
            lines = files[path][1].decode().split("\n")
            start = max(0, min((first + last) // 2 - self.size // 2, len(lines) - self.size))
            stop = max(last, min(len(lines), start + self.size))
            start = min(start, first - 1)
            shown[path, start] = Chunk(path, start + 1, stop, "\n".join(lines[start:stop]))
        return _ask(self.model, operation, list(shown.values()), "neutral", run)
