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


def test_prompt_numbers_excerpts_and_names_the_opposite_only_when_asked():
    plain = build_prompt("issues signed JWT tokens", ["code one", "code two"])
    assert "[1]" in plain and "[2]" in plain and "verifies" not in plain
    assert "verifies JWT tokens" in build_prompt("issues signed JWT tokens", ["code"], opposite="verifies JWT tokens")


@pytest.mark.parametrize("text, expected", [
    ('{"implemented": true, "excerpts": [2]}', [1]),
    ('```json\n{"implemented": true, "excerpts": [1, 3]}\n```', [0, 2]),
    ('{"implemented": false, "excerpts": []}', []),
])
def test_answers_are_parsed(text, expected):
    assert parse_answer(text, 3) == expected


@pytest.mark.parametrize("text", ["yes", '{"implemented": true, "excerpts": [9]}', '{"implemented": true, "excerpts": []}',
                                  '{"implemented": "true", "excerpts": [1]}', '{"implemented": false, "excerpts": [1]}',
                                  '{"implemented": true, "excerpts": [true]}'])
def test_invalid_answers_are_errors_not_rejections(text):
    with pytest.raises(ValueError):
        parse_answer(text, 3)
