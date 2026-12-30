import json
import subprocess
import sys

import pytest

from repo_evidence.__main__ import main
from repo_evidence.analysis.outcomes import outcomes
from repo_evidence.corpus.manifest import load_manifest
from repo_evidence.runner import records
from repo_evidence.tools.retrieval import Bm25, Embedding, RetrievalLlm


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

    def complete(model, prompt):
        lines = [i for i, part in enumerate(prompt.split("// File: ")[1:], 1) if "signWith" in part]
        return json.dumps({"implemented": bool(lines), "excerpts": lines})

    tools = {"embedding": Embedding(encode=flat), "llm": RetrievalLlm("stub", Embedding(encode=flat), complete)}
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
    tool = RetrievalLlm("stub", Embedding(encode=flat), lambda model, prompt: "no idea")
    rows = list(records(load_manifest(manifest), root, {"llm": tool}, repeat=2))
    assert [row["run"] for row in rows] == [0, 1, 0, 1]
    assert all(row["answer"] is None and row["error"] for row in rows)
    assert outcomes(rows, "llm", "edited", "correct") == {"K1": {"jwt_sign": 0}}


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
    assert [(row["variant"], row["expected"]) for row in rows] == [("original", True), ("edited", False)]
    with pytest.raises(FileExistsError):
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
