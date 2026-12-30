import subprocess

import pytest

from repo_evidence.corpus.snapshots import language_for_path, snapshot


@pytest.mark.parametrize("path, expected", [
    ("src/A.java", "java"), ("app/main.py", "python"), ("pom.xml", "config"), ("requirements-dev.txt", "config"),
    ("README.md", "document"), ("target/A.java", None), ("notes.txt", None), ("web/app.min.js", None),
    ("src/main/java/com/acme/build/TokenService.java", "java"), ("app/target/classes/a.yml", None),
    ("src/test/java/ATest.java", None), ("web/src/a.spec.ts", None), ("tests/a.py", None), ("app/latest/a.py", "python"),
])
def test_files_are_classified(path, expected):
    assert language_for_path(path) == expected


def test_reads_the_commit_and_not_the_working_tree(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(tmp_path), *args], text=True).strip()

    git("init", "-q")
    (tmp_path / "a.py").write_bytes(b"x = 1\n")
    git("add", "a.py")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture")
    (tmp_path / "a.py").write_bytes(b"x = 2\n")
    commit = git("rev-parse", "HEAD")
    assert snapshot(tmp_path, commit) == {"a.py": ("python", b"x = 1\n")}
    with pytest.raises(ValueError):
        snapshot(tmp_path, commit[:8])
