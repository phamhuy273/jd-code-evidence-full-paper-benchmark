"""Write the versions of one case, each as its own Git repository with a single commit.

Run with python -m repo_evidence.variants.build CASE.json. All checks happen before anything is written.
"""

import argparse
import ast
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile

from .control import control_edits
from .edits import apply, carry
from .masking import CUES, DOCUMENTS, NAMES, TRACES, mask, rename_map, unrelated_mask
from .removal import Unresolved, changed_lines, follow, remove
from .traces import count_cues, library_places, remove_traces
from ..corpus.manifest import check_evidence
from ..corpus.snapshots import CODE, is_generated, is_test, snapshot
from ..operations import OPERATIONS, locate


# Build outputs could still hold the code that a version no longer has.
_COMPILED = (".class", ".jar", ".war", ".ear", ".pyc", ".pyo")
_DATE = "2027-01-01T00:00:00+00:00"


def _all_files(repo, commit):
    files, skipped = {}, {}
    with subprocess.Popen(["git", "-C", str(repo), "archive", "--format=tar", commit], stdout=subprocess.PIPE) as child:
        with tarfile.open(fileobj=child.stdout, mode="r|") as archive:
            for entry in archive:
                parts = PurePosixPath(entry.name).parts
                if not entry.isfile() or ".." in parts or ".git" in parts:
                    continue
                reason = ("test code" if is_test(entry.name) else "build folder" if is_generated(entry.name)
                          else "compiled" if entry.name.lower().endswith(_COMPILED) else None)
                if reason:
                    skipped[entry.name] = reason
                else:
                    files[entry.name] = archive.extractfile(entry).read(), bool(entry.mode & 0o100)
    if child.returncode:
        raise ValueError(f"Could not read commit {commit}.")
    return files, skipped


def _write(target, files):
    for path, (raw, executable) in files.items():
        place = target / path
        place.parent.mkdir(parents=True, exist_ok=True)
        place.write_bytes(raw)
        place.chmod(0o755 if executable else 0o644)
    environment = {**os.environ, "GIT_AUTHOR_DATE": _DATE, "GIT_COMMITTER_DATE": _DATE,
                   "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def git(*arguments):
        return subprocess.run(["git", "-C", str(target), "-c", "core.autocrlf=false", "-c", "user.name=benchmark",
                               "-c", "user.email=benchmark@example.invalid", "-c", "commit.gpgsign=false", *arguments],
                              check=True, capture_output=True, text=True, env=environment).stdout.strip()

    git("init", "-q", "-b", "main")
    git("add", "-A", "-f")
    git("commit", "-q", "-m", "Snapshot")
    return git("rev-parse", "HEAD")


def _readable(language, raw):
    """Other languages and Python 2 are neither searched nor masked, so a person must look at them."""
    if language == "python":
        try:
            ast.parse(raw)
        except (SyntaxError, ValueError):
            return False
    return language not in CODE - {"java", "python"}


def _is_reviewed(path, reviewed):
    return any(path == entry or entry.endswith("/") and path.startswith(entry) for entry in reviewed)


def _move(files, evidence, edits, paths):
    """Return the evidence places where the edits put them."""
    moved = []
    for place in evidence:
        path = place["path"]
        first, last = carry(files[path][1], edits.get(path, ()), place["start_line"], place["end_line"])
        moved.append({"path": paths[path], "start_line": first, "end_line": last})
    return moved


def make_versions(files, operation, evidence, manual=(), keep=(), manual_opposite=(), reviewed=()):
    """Return variant -> (files, evidence, old path -> new path), and a report of what was done."""
    technology = OPERATIONS[operation].technology
    check_evidence(evidence, files)
    removed = remove(files, operation, manual)
    changed = changed_lines(files, removed)
    untouched = [place for place in evidence if not changed.get(place["path"], set()).intersection(
        range(place["start_line"], place["end_line"] + 1))]
    if untouched:
        raise Unresolved([(p["path"], p["start_line"], p["end_line"]) for p in untouched])
    unread = sorted(path for path, file in files.items() if not _readable(*file) and not _is_reviewed(path, reviewed))
    if unread:
        raise ValueError("Neither searched nor masked; check these by hand, then list them in reviewed: "
                         + ", ".join(unread))

    cues, same = CUES[technology], {path: path for path in files}
    names = rename_map(files, cues, keep)

    def masked(source, switches, words=cues, new_names=names, dropped=None):
        result, edits, paths = mask(source, words, new_names, switches, dropped)
        if len(result) != len(source):
            raise ValueError("Two files would get the same name after masking.")
        return result, edits, paths

    def checked(result, edits, paths):
        if len(locate(result, operation)) != len(locate(files, operation)):
            raise ValueError("Masking changed what the detector finds; add the library names involved to keep.")
        return result, _move(files, evidence, edits, paths), paths

    full_mask = masked(files, NAMES + DOCUMENTS)
    versions = {"original": (files, evidence, same), "removed": (removed, [], same), "masked": checked(*full_mask)}
    problems = {}
    try:
        bases = {"": removed, TRACES: remove_traces(removed, operation, manual_opposite)}
    except Unresolved as error:
        bases = {"": removed}
        problems["traces"] = str(error)
    for trace, base in bases.items():
        for switches in ("", NAMES, DOCUMENTS, NAMES + DOCUMENTS):
            if switches + trace:
                result, _, paths = masked(base, switches)
                versions["removed_" + (switches + trace).lower()] = result, [], paths

    size = sum(map(len, changed.values()))
    deletions, lines = control_edits(files, technology, size)
    if deletions:
        controlled = {**files, **{path: (files[path][0], apply(files[path][1], edits)) for path, edits in deletions.items()}}
        versions["control"] = controlled, _move(files, evidence, deletions, same), same
    else:
        problems["control"] = "no unused method was found"
    words, other_names, dropped = unrelated_mask(files, technology, full_mask[1], keep)
    if words or dropped:
        versions["control_mask"] = checked(*masked(files, NAMES + DOCUMENTS, words, other_names, dropped))
    else:
        problems["control_mask"] = "nothing unrelated could be masked"

    report = {"operation": operation, "removed_lines": size, "control_lines": lines, "problems": problems,
              "renamed": names, "renamed_in_control": other_names,
              "traces_left": library_places(bases[TRACES], technology) if TRACES in bases else None,
              "detected": [list(place) for place in locate(files, operation)], "versions": {}}
    for name, (after, _, paths) in versions.items():
        edited = changed_lines(files, {path: after[paths[path]] for path in files})
        report["versions"][name] = {
            "changed_files": sum(path in edited or paths[path] != path for path in files),
            "changed_lines": sum(map(len, edited.values())), "cues": count_cues(after, technology)}
    return versions, report


def build(case, root):
    """Write the versions below root and return the manifest entries."""
    name, operation = case["repository"], case["operation"]
    repo, folder = root / "03-raw" / case["checkout"], f"{name}-{operation}"
    patches, variants = root / "05-patches" / folder, root / "06-variants" / folder
    if patches.exists() or variants.exists():
        raise ValueError(f"{folder} already exists; delete both of its folders to build it again.")
    versions, report = make_versions(snapshot(repo, case["commit"]), operation, case["evidence"],
                                     case.get("manual", ()), case.get("keep", ()),
                                     case.get("manual_opposite", ()), case.get("reviewed", ()))
    # Test code is left out of every version, since the question is about the application.
    everything, report["left_out"] = _all_files(repo, case["commit"])
    # A switch can only be measured where the repository has that kind of cue.
    cues = [kind for kind in (NAMES, DOCUMENTS, TRACES) if report["versions"]["removed"]["cues"][kind]]
    # Where the evidence was, so that a model can be shown the right place in both versions.
    before, after = versions["original"][0], versions["removed"][0]
    former = []
    for place in case["evidence"]:
        path = place["path"]
        first, last = follow(before[path][1], after[path][1], place["start_line"], place["end_line"])
        former.append({"path": path, "start_line": first, "end_line": last})
    entries = []
    for variant, (files, evidence, paths) in versions.items():
        full = {paths.get(path, path): (files[paths[path]][1] if path in paths else raw, executable)
                for path, (raw, executable) in everything.items()}
        commit = _write(variants / variant, full)
        places = evidence if variant == "original" else former if variant == "removed" else []
        entries.append({"repository": name, "variant": variant, "checkout": f"06-variants/{folder}/{variant}",
                        "commit": commit, "questions": [{"operation": operation, "present": bool(evidence),
                                                         "evidence": evidence, "cues": cues, "places": places}]})
    commits = {entry["variant"]: entry["commit"] for entry in entries}
    patches.mkdir(parents=True)
    for variant in versions:
        if variant != "original":
            difference = subprocess.run(["git", "-C", str(variants / variant), "diff", "-M", "--binary", commits["original"], commits[variant]],
                                        env={**os.environ, "GIT_ALTERNATE_OBJECT_DIRECTORIES":
                                             str((variants / "original" / ".git" / "objects").resolve())},
                                        check=True, capture_output=True)
            (patches / f"{variant}.patch").write_bytes(difference.stdout)
    (patches / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return entries, report


def main():
    parser = argparse.ArgumentParser(description="Write the versions of one case.")
    parser.add_argument("case", type=Path, help="JSON file described in data/README.md")
    parser.add_argument("--root", type=Path, default=Path("data"))
    parser.add_argument("--manifest", type=Path, required=True, help="new manifest file for this case")
    args = parser.parse_args()
    if args.manifest.exists():
        parser.error(f"{args.manifest} already exists")
    try:
        entries, report = build(json.loads(args.case.read_text(encoding="utf-8-sig")), args.root)
    except ValueError as error:
        parser.exit(1, f"{error}\n")
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    args.manifest.write_text(json.dumps({"snapshots": entries}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(entries)} versions; {report['removed_lines']} lines changed by the removal.")
    if report["traces_left"]:
        print("Code that still uses the library in the versions without T: " + ", ".join(report["traces_left"]))
    for part, problem in report["problems"].items():
        print(f"Missing versions ({part}): {problem}")


if __name__ == "__main__":
    main()
