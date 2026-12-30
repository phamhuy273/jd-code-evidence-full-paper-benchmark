import subprocess

import pytest

from repo_evidence.corpus.candidates import collect
from repo_evidence.corpus.checkout import checkout


SHA = "a" * 40


def item(name, path, fork=False):
    return {"path": path, "html_url": f"https://github.com/{name}/blob/{SHA}/{path}",
            "repository": {"full_name": name, "fork": fork}}


def test_candidates_are_merged_and_forks_are_dropped():
    def search(query, page):
        if query == "io.jsonwebtoken jjwt filename:pom.xml":
            return [item("a/one", "pom.xml"), item("a/fork", "pom.xml", fork=True), item("a/two", "module/pom.xml")]
        if query == "spring-kafka filename:pom.xml":
            return [item("a/one", "pom.xml")]
        return []

    assert collect(search) == [{"repository": "a/one", "language": "java", "commit": SHA,
                                "jwt": "io.jsonwebtoken jjwt", "http": "", "messaging": "spring-kafka"}]


def test_checkout_pins_the_commit_and_can_be_repeated(tmp_path):
    origin = tmp_path / "host" / "a" / "one"
    origin.mkdir(parents=True)

    def git(*args):
        return subprocess.check_output(["git", "-C", str(origin), *args], text=True).strip()

    git("init", "-q")
    (origin / "a.py").write_text("x = 1\n")
    git("add", "a.py")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Fixture")
    commit = git("rev-parse", "HEAD")
    for _ in range(2):
        target = checkout("a/one", commit, tmp_path / "raw", host=f"file://{tmp_path}/host/")
        assert target.name == "a__one"
        pinned = subprocess.check_output(["git", "-C", str(target), "rev-parse", "pinned"], text=True).strip()
        assert pinned == commit


@pytest.mark.parametrize("repository, commit", [("../x", SHA), ("a/b", "main"), ("a", SHA)])
def test_checkout_rejects_unpinned_or_odd_names(tmp_path, repository, commit):
    with pytest.raises(ValueError):
        checkout(repository, commit, tmp_path)
