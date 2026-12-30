import json
import subprocess
import sys

import pytest

from repo_evidence.__main__ import main
from repo_evidence.analysis.outcomes import error_rates, outcomes
from repo_evidence.corpus.manifest import load_manifest
from repo_evidence.runner import coverage, line_overlap, records
from repo_evidence.tools import Citation
from repo_evidence.tools.llm import Model
from repo_evidence.tools.retrieval import Bm25, Embedding, RetrievalLlm


def model(reply, temperature=0.0):
    """A model whose replies come from reply(prompt, seed)."""
    return Model("stub", temperature, lambda name, messages, temperature, seed: (
        {"role": "assistant", "content": reply(messages[-1]["content"], seed)}, 10, 5))


PATH = "src/main/java/demo/Tokens.java"
SIGN = b"""package demo;
import io.jsonwebtoken.Jwts;
class Tokens {
    String issue() { return Jwts.builder().signWith(key).compact(); }
}
"""


def commit(repo, files):
    for path, raw in files.items():
        target = repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()

    git("init", "-q")
    git("add", "-A")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture")
    return git("rev-parse", "HEAD")


def version(root, variant, files, evidence):
    return {"repository": "K1", "variant": variant, "checkout": variant, "commit": commit(root / variant, files),
            "questions": [{"operation": "jwt_sign", "present": bool(evidence), "evidence": evidence}]}


@pytest.fixture
def study(tmp_path):
    root = tmp_path / "raw"
    readme = {"README.md": b"This application issues signed JWT tokens.\n"}
    place = {"path": PATH, "start_line": 4, "end_line": 4}
    snapshots = [version(root, "original", {PATH: SIGN, **readme}, [place]),
                 version(root, "edited", {PATH: b"package demo;\nclass Tokens { }\n", **readme}, [])]
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"snapshots": snapshots}), encoding="utf-8")
    return manifest, root


def flat(texts):
    return [[1.0, 0.0]] * len(texts)


def test_versions_of_one_repository_are_compared(study):
    manifest, root = study

    def reply(prompt, run):
        lines = [i for i, part in enumerate(prompt.split("// File: ")[1:], 1) if "signWith" in part]
        return json.dumps({"answer": "yes" if lines else "no", "excerpts": lines})

    tools = {"embedding": Embedding(encode=flat), "llm": RetrievalLlm(model(reply), Embedding(encode=flat))}
    rows = list(records(load_manifest(manifest), root, tools))
    assert outcomes(rows, "embedding", "edited") == {"K1": {"jwt_sign": 1}}
    assert outcomes(rows, "embedding", "edited", "correct") == {"K1": {"jwt_sign": 0}}
    assert outcomes(rows, "embedding", "edited", "cited") == {"K1": {"jwt_sign": 0}}
    assert outcomes(rows, "llm", "original", "cited") == {"K1": {"jwt_sign": 1}}
    assert outcomes(rows, "llm", "edited", "correct") == {"K1": {"jwt_sign": 1}}
    with pytest.raises(ValueError):
        outcomes(rows, "llm", "missing")


def test_invalid_model_reply_is_an_error_not_a_no(study):
    manifest, root = study
    tool = RetrievalLlm(model(lambda *_: "no idea"), Embedding(encode=flat))
    rows = list(records(load_manifest(manifest), root, {"llm": tool}, repeat=2))
    assert sorted(row["run"] for row in rows) == [0, 0, 1, 1]
    assert all(row["answer"] is None and row["error"] and [turn["reply"] for turn in row["log"]] == ["no idea"] * 3 for row in rows)
    assert error_rates(rows, "llm") == {"original": 1.0, "edited": 1.0}
    assert outcomes(rows, "llm", "edited", "correct") == {"K1": {"jwt_sign": 0}}


def test_order_is_random_but_repeatable(study):
    manifest, root = study
    order = [[(row["variant"], row["run"]) for row in records(load_manifest(manifest), root, {"bm25": Bm25(1)}, 5, seed=seed)]
             for seed in (1, 1, 2)]
    assert order[0] == order[1] != order[2] and sorted(order[0]) == sorted(order[2]) and order[0] != sorted(order[0])


def test_documents_can_be_hidden(study):
    manifest, root = study
    tools = {"bm25": Bm25(threshold=0.01)}
    seen = [{cited["path"] for row in records(load_manifest(manifest), root, tools, code_only=hidden)
             for cited in row["citations"]} for hidden in (False, True)]
    assert "README.md" in seen[0] and "README.md" not in seen[1]


def test_command_writes_settings_and_records(study, tmp_path, monkeypatch):
    manifest, root = study
    output = tmp_path / "out" / "run.jsonl"
    monkeypatch.setattr(sys, "argv", ["repo_evidence", str(manifest), "--tool", "bm25", "--bm25-threshold", "0.5",
                                      "--checkout-root", str(root), "--output", str(output)])
    main()
    header, *rows = map(json.loads, output.read_text(encoding="utf-8").splitlines())
    assert header["settings"]["bm25_threshold"] == 0.5
    assert {(row["variant"], row["expected"]) for row in rows} == {("original", True), ("edited", False)}
    with pytest.raises(FileExistsError):
        main()
    # Cut the last answer in half, as a power failure would.
    whole = output.read_bytes()
    output.write_bytes(whole[:-40])
    sys.argv.append("--resume")
    main()
    assert output.read_bytes() == whole
    sys.argv[sys.argv.index("0.5")] = "0.6"
    with pytest.raises(SystemExit):
        main()


@pytest.mark.parametrize("change", [{"present": False}, {"operation": "unknown"}, {"evidence": []}])
def test_inconsistent_questions_are_rejected(study, change):
    manifest, _ = study
    data = json.loads(manifest.read_text())
    data["snapshots"][0]["questions"][0].update(change)
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        load_manifest(manifest)


def test_evidence_must_point_at_code(study):
    manifest, root = study
    data = load_manifest(manifest)
    data["snapshots"][0]["questions"][0]["evidence"][0]["end_line"] = 99
    with pytest.raises(ValueError):
        list(records(data, root, {}))


def test_unsupported_yes_counts_as_a_claim(study):
    manifest, root = study
    tool = RetrievalLlm(model(lambda *_: '{"answer": "yes", "excerpts": []}'), Embedding(encode=flat))
    rows = list(records(load_manifest(manifest), root, {"llm": tool}))
    assert outcomes(rows, "llm", "edited") == {"K1": {"jwt_sign": 1}}
    assert outcomes(rows, "llm", "original", "cited") == {"K1": {"jwt_sign": 0}}
    original = next(row for row in rows if row["variant"] == "original")
    assert original["retrieval_coverage"] == 1 and original["citation_coverage"] == 0


def test_runs_are_averaged(study):
    manifest, root = study
    tool = RetrievalLlm(model(lambda prompt, run: json.dumps({"answer": "no" if run else "yes", "excerpts": []})),
                        Embedding(encode=flat))
    rows = list(records(load_manifest(manifest), root, {"llm": tool}, repeat=2))
    assert outcomes(rows, "llm", "edited") == {"K1": {"jwt_sign": 0.5}}


def test_long_evidence_may_span_several_citations():
    place = [{"path": "a", "start_line": 31, "end_line": 90}]
    assert coverage(place, [Citation("a", 1, 50)]) == pytest.approx(1 / 3)
    assert coverage(place, [Citation("a", 1, 50), Citation("a", 41, 90)]) == 1
    assert coverage(place, [Citation("b", 1, 90)]) == coverage([], [Citation("a", 1, 9)]) == 0


def test_unreadable_replies_are_asked_again_and_abstaining_is_not_a_claim(study):
    manifest, root = study
    replies = []

    def reply(prompt, run):
        replies.append(run)
        return "hm" if len(replies) < 3 else '{"answer": "insufficient", "excerpts": []}'

    rows = list(records(load_manifest(manifest), root, {"llm": RetrievalLlm(model(reply), Embedding(encode=flat))}))
    assert replies == [0, 1000, 2000, 0]
    assert all(row["answer"] is False and row["abstained"] and row["error"] is None for row in rows)


def test_citations_are_scored_by_line():
    place = [{"path": "a", "start_line": 1, "end_line": 4}]
    assert line_overlap(place, [Citation("a", 3, 10)]) == (0.25, 0.5)
    assert line_overlap(place, []) == (None, 0) and line_overlap([], [Citation("a", 1, 2)]) == (0, None)
