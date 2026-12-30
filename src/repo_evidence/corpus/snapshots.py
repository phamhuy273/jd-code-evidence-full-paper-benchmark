"""Read the source, dependency and documentation files of an immutable Git commit."""

from pathlib import PurePosixPath
import re
import subprocess
import tarfile


MAX_BYTES = 2 * 1024 * 1024
SKIP = frozenset({"node_modules", ".git", "dist", "build", "target", ".venv", "venv", ".next",
                  "vendor", "third_party", "third-party", "__pycache__", "coverage"})
LANGUAGES = {".java": "java", ".kt": "kotlin", ".py": "python", ".js": "javascript", ".jsx": "javascript",
             ".ts": "typescript", ".tsx": "typescript", ".gradle": "config", ".kts": "config", ".toml": "config",
             ".properties": "config", ".yml": "config", ".yaml": "config", ".md": "document", ".rst": "document"}
NAMES = {"pom.xml": "config", "pipfile": "config", "setup.cfg": "config", "package.json": "config",
         "dockerfile": "config", "readme": "document", "readme.txt": "document"}
CODE = frozenset({"java", "kotlin", "python", "javascript", "typescript"})


_TEST = re.compile(r"(?:^|/)(?:tests?|__tests__|testing|e2e|cypress)/|(?:^|/)src/(?:it|integrationTest|testFixtures)/|"
                   r"(?:^|/)(?:test_[^/]*|[^/]*_test|conftest)\.py$|[^/]*(?:Test|Tests|IT)\.(?:java|kt)$|"
                   r"\.(?:test|spec)\.[jt]sx?$")


def is_test(path):
    """Test code is outside the question, which is about what the application does."""
    return bool(_TEST.search(path))


def is_generated(path):
    """Build folders are skipped, but a Java package below src may be called build or target."""
    folders = [part.lower() for part in PurePosixPath(path).parts[:-1]]
    if "src" in folders:
        folders = folders[:folders.index("src")]
    return bool(SKIP.intersection(folders))


def language_for_path(path):
    entry = PurePosixPath(path)
    if is_generated(path) or is_test(path):
        return None
    name = entry.name.lower()
    if name.endswith((".min.js", ".min.jsx")):
        return None
    if re.fullmatch(r"requirements[\w.-]*\.txt", name):
        return "config"
    return NAMES.get(name) or LANGUAGES.get(entry.suffix.lower())


def _git(repo, *arguments):
    return ["git", "-C", str(repo), *arguments]


def snapshot(repo, commit, paths=()):
    if not re.fullmatch(r"[0-9a-f]{40}", commit):
        raise ValueError("Snapshot must use a full, lowercase commit SHA.")
    resolved = subprocess.check_output(_git(repo, "rev-parse", "--verify", commit + "^{commit}"),
                                       text=True).strip()
    if resolved != commit:
        raise ValueError(f"Snapshot object is not a commit: {commit}")
    if any(PurePosixPath(path).is_absolute() or ".." in PurePosixPath(path).parts for path in paths):
        raise ValueError("Snapshot paths must be relative to the Git repository.")

    files = {}
    with subprocess.Popen(_git(repo, "--literal-pathspecs", "archive", "--format=tar", commit, "--", *paths),
                          stdout=subprocess.PIPE) as child:
        with tarfile.open(fileobj=child.stdout, mode="r|") as archive:
            for entry in archive:
                language = language_for_path(entry.name)
                if entry.isfile() and language and entry.size <= MAX_BYTES:
                    raw = archive.extractfile(entry).read()
                    try:
                        raw.decode("utf-8")
                    except UnicodeDecodeError:
                        continue
                    files[entry.name] = (language, raw)
        if child.wait():
            raise ValueError(f"Could not read snapshot {commit}.")
    if not files:
        raise ValueError(f"No supported UTF-8 source files at {commit}.")
    return files
