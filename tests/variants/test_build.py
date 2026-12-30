import ast
import json
import subprocess
import sys

import pytest

from repo_evidence.corpus.manifest import check_evidence, load_manifest
from repo_evidence.corpus.snapshots import snapshot
from repo_evidence.operations import locate
from repo_evidence.variants import build as module
from repo_evidence.variants.edits import Edit, apply, carry
from repo_evidence.variants.masking import CUES, mask, rename_map
from repo_evidence.variants.traces import count_cues, remove_traces


SERVICE = "src/main/java/demo/JwtService.java"
FILES = {
    SERVICE: """package demo;
import io.jsonwebtoken.Jwts;
/** Creates JWT tokens. */
class JwtService {
    private String token;
    // Signs the token
    String createToken(String user) {
        return Jwts.builder().subject(user).signWith(key).compact();
    }
    int unusedTotal(int amount) {
        return amount + 1;
    }
}
""",
    "src/main/java/demo/Login.java": "package demo;\nclass Login { JwtService jwtService; String run() { return jwtService.createToken(\"a\"); } }\n",
    "README.md": "# Demo\nIssues JWT tokens.\nRun it.\n",
    "pom.xml": "<artifactId>jjwt</artifactId>\n",
}


def test_labels_move_with_the_code():
    raw = b"one\ntwo\n  three\nfour\n"
    edits = [Edit(0, 4), Edit(10, 15, b"3\n+")]
    assert apply(raw, edits) == b"two\n  3\n+\nfour\n"
    assert carry(raw, edits, 4, 4) == (4, 4)
    assert carry(raw, edits, 2, 3) == (1, 3)
    with pytest.raises(ValueError):
        carry(raw, edits, 1, 1)


def test_masking_renames_declared_names_only():
    files = {path: ("java" if path.endswith(".java") else "document" if path.endswith(".md") else "config", text.encode())
             for path, text in FILES.items()}
    names = rename_map(files, CUES["jwt"])
    assert names == {"JwtService": "CoreService", "createToken": "createItem", "jwtService": "coreService", "token": "item"}
    masked, _, paths = mask(files, CUES["jwt"], names)
    text = masked["src/main/java/demo/CoreService.java"][1].decode()
    assert paths[SERVICE] == "src/main/java/demo/CoreService.java"
    assert "Jwts.builder()" in text and "Creates" not in text and "Signs" not in text
    assert masked["README.md"][1] == b"# Demo\nRun it.\n"
    assert len(locate(masked, "jwt_sign")) == 1


def test_masking_python_keeps_library_calls():
    code = ('import jwt\nfrom .jwt_tools import KEY\n\ndef create_token(user):\n    """Make a JWT for đ."""\n'
            "    đ = 1; token = jwt.encode(user, KEY, algorithm='HS256')  # the token\n    return f'{token}'\n")
    files = {"app/main.py": ("python", code.encode()), "app/jwt_tools.py": ("python", b"KEY = 'k'\n")}
    names = rename_map(files, CUES["jwt"])
    masked, _, paths = mask(files, CUES["jwt"], names)
    text = masked["app/main.py"][1].decode()
    ast.parse(text)
    assert paths["app/jwt_tools.py"] == "app/core_tools.py" and "from .core_tools import KEY" in text
    assert "item = jwt.encode(" in text and "f'{item}'" in text and "def create_item" in text
    assert "JWT" not in text and "the token" not in text


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


@pytest.fixture
def case(tmp_path):
    repo = tmp_path / "data" / "03-raw" / "a__one"
    for path, text in {**FILES, "lib/old.jar": "x", "src/test/java/demo/JwtTest.java": "class JwtTest { }\n", "target/A.java": "x"}.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text)
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "Fixture")
    return tmp_path / "data", {"repository": "K1", "checkout": "a__one", "commit": git(repo, "rev-parse", "HEAD"),
                               "operation": "jwt_sign", "evidence": [{"path": SERVICE, "start_line": 8, "end_line": 8}]}


def test_all_versions_are_written_with_matching_answers(case, monkeypatch):
    root, data = case
    path, manifest = root / "case.json", root / "07-manifests" / "K1.json"
    path.write_text(json.dumps(data))
    monkeypatch.setattr(sys, "argv", ["build", str(path), "--root", str(root), "--manifest", str(manifest)])
    module.main()
    entries = load_manifest(manifest)["snapshots"]
    assert [(entry["variant"], entry["questions"][0]["present"]) for entry in entries] == [
        ("original", True), ("removed", False), ("masked", True), ("removed_n", False), ("removed_d", False),
        ("removed_nd", False), ("removed_t", False), ("removed_nt", False), ("removed_dt", False),
        ("removed_ndt", False), ("control", True), ("control_mask", True)]
    places = [entry["questions"][0]["places"] for entry in entries[:3]]
    assert places == [[{"path": SERVICE, "start_line": 8, "end_line": 8}]] * 2 + [[]]
    assert entries[0]["questions"][0]["cues"] == ["N", "D", "T"]
    for entry in entries:
        repo, question = root / entry["checkout"], entry["questions"][0]
        files = snapshot(repo, entry["commit"])
        check_evidence(question["evidence"], files)
        for place in question["evidence"]:
            assert b"compact()" in files[place["path"]][1].split(b"\n")[place["start_line"] - 1]
        assert bool(locate(files, "jwt_sign")) == question["present"]
        assert git(repo, "rev-list", "--all", "--count") == "1"
        assert "JwtTest" not in git(repo, "ls-files")
        assert "old.jar" not in git(repo, "ls-files") and "target" not in git(repo, "ls-files")
    removed = (root / "05-patches/K1-jwt_sign/removed.patch").read_text()
    assert "-        return Jwts" in removed and "+        return java.util.UUID" in removed
    assert "unusedTotal" in (root / "05-patches/K1-jwt_sign/control.patch").read_text()
    with pytest.raises(SystemExit):
        module.main()


def test_evidence_the_edit_missed_stops_the_build(case):
    root, data = case
    data["evidence"].append({"path": "src/main/java/demo/Login.java", "start_line": 2, "end_line": 2})
    with pytest.raises(ValueError, match="Login.java:2-2"):
        module.build(data, root)
    assert not (root / "06-variants").exists()


def test_files_nobody_searched_need_a_review():
    files = {SERVICE: ("java", FILES[SERVICE].encode()), "old.py": ("python", b"print 'token'\n"),
             "A.kt": ("kotlin", b"class A\n"), "ok.py": ("python", b"x = 1\n")}
    evidence = [{"path": SERVICE, "start_line": 8, "end_line": 8}]
    with pytest.raises(ValueError, match="A.kt, old.py"):
        module.make_versions(files, "jwt_sign", evidence)
    versions, _ = module.make_versions(files, "jwt_sign", evidence, reviewed=["A.kt", "old.py"])
    assert versions["masked"][0]["old.py"] == files["old.py"]


def test_library_packages_keep_their_names():
    files = {"src/main/java/demo/api/A.java": ("java", b"package demo.api;\nimport org.junit.jupiter.api.Test;\nclass A { int api; }\n"),
             "src/main/java/demo/B.java": ("java", b"package demo;\nimport demo.web.UserController;\nclass B { }\n"),
             "src/main/java/demo/web/UserController.java": ("java", b"package demo.web;\npublic class UserController { }\n")}
    names = rename_map(files, CUES["http"])
    assert names == {"UserController": "UserUnit"}


def test_switches_remove_only_their_own_cues():
    files = {path: ("java" if path.endswith(".java") else "document" if path.endswith(".md") else "config", text.encode())
             for path, text in FILES.items()}
    files["pom.xml"] = "config", b"<a>\n<dependency>\n<artifactId>jjwt</artifactId>\n</dependency>\n<b/>\n</a>\n"
    files["app.yml"] = "config", b"jwt:\n  secret: x\nserver: 1\n"
    versions, report = module.make_versions(files, "jwt_sign", [{"path": SERVICE, "start_line": 8, "end_line": 8}])
    left = {name: {kind: bool(found["cues"][kind]) for kind in "NDT"} for name, found in report["versions"].items()}
    for hidden in ("n", "d", "t", "nd", "nt", "dt", "ndt"):
        assert left["removed_" + hidden] == {kind: kind.lower() not in hidden for kind in "NDT"}, hidden
    assert all(left["control"].values()) and all(left["control_mask"].values())
    assert versions["removed_t"][0]["app.yml"][1] == b"server: 1\n"
    assert versions["removed_t"][0]["pom.xml"][1] == b"<a>\n<b/>\n</a>\n"


def test_traces_include_the_opposite_operation():
    code = b"""from kafka import KafkaProducer, KafkaConsumer
producer = KafkaProducer()

def notify(x):
    print(x)
    producer.send("t", x)

def read():
    for m in KafkaConsumer("t"):
        print(m)
"""
    files = {"app.py": ("python", code)}
    with pytest.raises(ValueError, match="after the operation"):
        remove_traces(files, "message_publish")
    versions, report = module.make_versions(files, "message_publish", [{"path": "app.py", "start_line": 6, "end_line": 6}])
    assert "removed_t" not in versions and "app.py:8" in report["problems"]["traces"]
    edit = {"path": "app.py", "old": 'for m in KafkaConsumer("t"):', "new": "for m in []:"}
    versions, _ = module.make_versions(files, "message_publish", [{"path": "app.py", "start_line": 6, "end_line": 6}],
                                       manual_opposite=[edit])
    assert "KafkaConsumer(" not in versions["removed_t"][0]["app.py"][1].decode()


def test_control_mask_leaves_library_methods_alone():
    code = ("import jwt\n\ndef total(basket, spare):\n    return basket + spare\n\ndef issue(user):\n    encoder = 1\n"
            "    print(user.spare())\n    return jwt.encode(user, 'k')\n")
    files = {"app.py": ("python", code.encode()), "README.md": ("document", b"Shop\nMakes JWT tokens.\nSells fruit.\n")}
    versions, report = module.make_versions(files, "jwt_sign", [{"path": "app.py", "start_line": 9, "end_line": 9}])
    masked = versions["control_mask"][0]
    assert b"user.spare()" in masked["app.py"][1] and b"jwt.encode(" in masked["app.py"][1]
    assert b"Makes JWT tokens." in masked["README.md"][1] and len(masked["README.md"][1].splitlines()) == 2
    assert report["traces_left"] == []
