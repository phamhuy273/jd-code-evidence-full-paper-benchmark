"""Load and check the list of repository versions and the expected answer to each question."""

import json

from ..operations import OPERATIONS


def load_manifest(path):
    manifest = json.loads(path.read_text(encoding="utf-8-sig"))
    if not manifest.get("snapshots"):
        raise ValueError("The manifest has no snapshots.")
    seen = set()
    for snapshot in manifest["snapshots"]:
        where = snapshot["repository"], snapshot["variant"]
        if not snapshot["questions"]:
            raise ValueError(f"No questions for {where}.")
        for question in snapshot["questions"]:
            key = *where, question["operation"]
            if question["operation"] not in OPERATIONS:
                raise ValueError(f"Unknown operation: {question['operation']}")
            if key in seen:
                raise ValueError(f"Duplicate question: {key}")
            if type(question["present"]) is not bool or question["present"] != bool(question["evidence"]):
                raise ValueError(f"The expected answer and its evidence disagree: {key}")
            seen.add(key)
    return manifest


def check_evidence(evidence, files):
    for place in evidence:
        path, first, last = place["path"], place["start_line"], place["end_line"]
        if path not in files:
            raise ValueError(f"Evidence file is not in the snapshot: {path}")
        lines = files[path][1].split(b"\n")
        if not 1 <= first <= last <= len(lines) or not b"".join(lines[first - 1:last]).strip():
            raise ValueError(f"Invalid evidence lines in {path}: {first}-{last}")
