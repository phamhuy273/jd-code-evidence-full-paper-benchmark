"""Ask each tool every question about every repository version and save one record per answer."""

from functools import lru_cache
from random import Random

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


def key(record):
    return tuple(record[name] for name in ("repository", "variant", "operation", "tool", "run"))


def records(manifest, checkout_root, tools, repeat=1, code_only=False, seed=2027, done=()):
    """Yield one record per answer. Each tool gets its own random order, and answers already done are skipped."""
    checkout_root = checkout_root.resolve()

    @lru_cache(maxsize=16)
    def load(index):
        version = manifest["snapshots"][index]
        checkout = (checkout_root / version["checkout"]).resolve()
        if not checkout.is_relative_to(checkout_root):
            raise ValueError("Snapshot checkout is outside the checkout root.")
        files = snapshot(checkout, version["commit"])
        for question in version["questions"]:
            check_evidence(question["evidence"], files)
        return {path: file for path, file in files.items() if file[0] in CODE} if code_only else files

    # Find wrong evidence before a long run starts, not in the middle of it.
    for index, version in enumerate(manifest["snapshots"]):
        if any(question["evidence"] for question in version["questions"]):
            load(index)
    for name, tool in tools.items():
        # One tool at a time, or a small machine would swap models at every question.
        jobs = [(index, question, run) for index, version in enumerate(manifest["snapshots"])
                for question in version["questions"] for run in range(repeat)]
        Random(f"{seed} {name}").shuffle(jobs)
        for index, question, run in jobs:
            version = manifest["snapshots"][index]
            asked = {"repository": version["repository"], "variant": version["variant"],
                     "operation": question["operation"], "tool": name, "run": run}
            if key(asked) in done:
                continue
            extra = ()
            if getattr(tool, "needs_places", False):
                if not question.get("places"):
                    continue
                extra = (question["places"],)
            answer = tool(question["operation"], load(index), run, *extra)
            precision, recall = line_overlap(question["evidence"], answer.citations)
            yield {
                **asked, "commit": version["commit"], "cues": question.get("cues"), "expected": question["present"],
                "answer": answer.present, "abstained": answer.abstained, "score": answer.score, "error": answer.error,
                "citations": [cited._asdict() for cited in answer.citations],
                "retrieved": [found._asdict() for found in answer.retrieved],
                "citation_coverage": coverage(question["evidence"], answer.citations),
                "citation_precision": precision, "citation_recall": recall,
                "retrieval_coverage": coverage(question["evidence"], answer.retrieved),
                "log": list(answer.log),
            }
