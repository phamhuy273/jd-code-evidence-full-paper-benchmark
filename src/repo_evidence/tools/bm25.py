"""Score code excerpts with Okapi BM25 over words split from identifiers."""

from collections import Counter
from math import log
import re


_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+|[^\W\d_a-zA-Z]+")


def _words(text):
    return [word.lower() for word in _WORD.findall(text)]


def bm25_scores(query, texts, k1=1.2, b=0.75):
    documents = [Counter(_words(text)) for text in texts]
    lengths = [sum(document.values()) for document in documents]
    average = sum(lengths) / len(lengths) if lengths else 0
    scores = [0.0] * len(documents)
    for term in dict.fromkeys(_words(query)):
        containing = sum(term in document for document in documents)
        if not containing:
            continue
        weight = log(1 + (len(documents) - containing + 0.5) / (containing + 0.5))
        for i, document in enumerate(documents):
            if count := document[term]:
                scores[i] += weight * count * (k1 + 1) / (count + k1 * (1 - b + b * lengths[i] / average))
    return scores
