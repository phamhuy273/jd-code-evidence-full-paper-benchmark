"""Tools that decide from retrieved excerpts: by score alone, or by asking a language model."""

from math import fsum, hypot, isfinite

from . import Answer, Citation
from .bm25 import bm25_scores
from .chunking import chunks
from .embedding import embed
from .llm import build_prompt, ollama_complete, parse_answer
from ..operations import OPERATIONS


def _query(operation):
    return "The application " + OPERATIONS[operation].statement


def _all_chunks(files):
    return [chunk for path, (_, raw) in files.items() for chunk in chunks(path, raw)]


def _top(found, scores, limit):
    ranked = sorted(zip(found, scores, strict=True), key=lambda item: (-item[1], item[0].path, item[0].start_line))
    return ranked[:limit]


def _by_score(ranked, threshold):
    kept = [chunk for chunk, score in ranked if score >= threshold]
    return Answer(bool(kept), tuple(Citation(*chunk[:3]) for chunk in kept), ranked[0][1] if ranked else None)


class Bm25:
    def __init__(self, threshold, top_k=5):
        self.threshold, self.top_k = threshold, top_k

    def __call__(self, operation, files):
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

    def __call__(self, operation, files):
        return _by_score(self.retrieve(operation, files), self.threshold)


class RetrievalLlm:
    """The model sees only the excerpts that the embedding search returns."""

    def __init__(self, model, search, complete=ollama_complete):
        self.model, self.search, self.complete = model, search, complete

    def __call__(self, operation, files):
        ranked = self.search.retrieve(operation, files)
        reply = self.complete(self.model, build_prompt(OPERATIONS[operation].statement,
                                                       [chunk.text() for chunk, _ in ranked]))
        try:
            confirmed = parse_answer(reply, len(ranked))
        except ValueError as failure:
            return Answer(None, error=str(failure))
        return Answer(bool(confirmed), tuple(Citation(*ranked[i][0][:3]) for i in confirmed))
