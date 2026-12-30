"""Ask each tool every question about every repository version and save one record per answer."""

from .corpus.manifest import check_evidence
from .corpus.snapshots import CODE, snapshot


def coverage(evidence, citations):
    """Largest share of one evidence place whose lines are cited; long evidence may span several citations."""
    best = 0.0
    for place in evidence:
        lines = set(range(place["start_line"], place["end_line"] + 1))
        cited = {line for c in citations if c.path == place["path"] for line in range(c.start_line, c.end_line + 1)}
        best = max(best, len(lines & cited) / len(lines))
    return best


def line_overlap(evidence, citations):
    """Return the share of cited lines that are evidence, and the share of evidence lines that are cited."""
    truth = {(p["path"], line) for p in evidence for line in range(p["start_line"], p["end_line"] + 1)}
    cited = {(c.path, line) for c in citations for line in range(c.start_line, c.end_line + 1)}
    shared = len(truth & cited)
    return shared / len(cited) if cited else None, shared / len(truth) if truth else None


def records(manifest, checkout_root, tools, repeat=1, code_only=False):
    checkout_root = checkout_root.resolve()
    for version in manifest["snapshots"]:
        checkout = (checkout_root / version["checkout"]).resolve()
        if not checkout.is_relative_to(checkout_root):
            raise ValueError("Snapshot checkout is outside the checkout root.")
        files = snapshot(checkout, version["commit"])
        for question in version["questions"]:
            check_evidence(question["evidence"], files)
        if code_only:
            files = {path: file for path, file in files.items() if file[0] in CODE}
        for name, tool in tools.items():
            for question in version["questions"]:
                for run in range(repeat):
                    answer = tool(question["operation"], files, run)
                    precision, recall = line_overlap(question["evidence"], answer.citations)
                    yield {
                        "repository": version["repository"], "variant": version["variant"],
                        "commit": version["commit"], "operation": question["operation"], "tool": name, "run": run,
                        "expected": question["present"], "answer": answer.present, "score": answer.score,
                        "citations": [cited._asdict() for cited in answer.citations],
                        "abstained": answer.abstained, "cues": question.get("cues"),
                        "retrieved": [found._asdict() for found in answer.retrieved],
                        "citation_coverage": coverage(question["evidence"], answer.citations),
                        "citation_precision": precision, "citation_recall": recall,
                        "retrieval_coverage": coverage(question["evidence"], answer.retrieved),
                        "error": answer.error, "raw": answer.raw,
                    }
