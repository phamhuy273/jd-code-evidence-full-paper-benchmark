import pytest

from repo_evidence.tools.bm25 import bm25_scores
from repo_evidence.tools.llm import build_prompt, parse_answer


def test_bm25_splits_identifiers_and_prefers_rare_terms():
    texts = ["String createToken(User user)", "String readUser(User user)", "void saveUser(User user)"]
    scores = bm25_scores("create a token for the user", texts)
    assert scores[0] > max(scores[1:])
    assert bm25_scores("kafka", texts) == [0.0, 0.0, 0.0]


def test_bm25_handles_no_documents():
    assert bm25_scores("x", []) == []


def test_only_the_strict_prompt_warns_about_cues():
    neutral, strict = (build_prompt("issues signed JWT tokens", ["one", "two"], name) for name in ("neutral", "strict"))
    assert "[1]" in neutral and "[2]" in neutral
    assert "not enough" not in neutral and "dependencies" not in neutral and "names, comments" in strict


@pytest.mark.parametrize("text, decision, cited, has_problem", [
    ('{"answer": "yes", "excerpts": [2]}', "yes", [1], False),
    ('```json\n{"answer": "yes", "excerpts": [1, 3]}\n```', "yes", [0, 2], False),
    ('{"answer": "no", "excerpts": []}', "no", [], False),
    ('{"answer": "insufficient", "excerpts": []}', "insufficient", [], False),
    ('{"answer": "yes", "excerpts": []}', "yes", [], True),
    ('{"answer": "yes", "excerpts": [9]}', "yes", [], True),
    ('{"answer": "yes"}', "yes", [], True),
    ("yes", None, [], True),
    ('{"answer": true, "excerpts": [1]}', None, [], True),
])
def test_the_decision_is_kept_apart_from_the_citations(text, decision, cited, has_problem):
    found = parse_answer(text, 3)
    assert found[:2] == (decision, cited) and bool(found[2]) == has_problem
