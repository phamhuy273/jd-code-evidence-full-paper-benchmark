"""Ask each tool every question about every repository version and save one record per answer."""

from .corpus.manifest import check_evidence
from .corpus.snapshots import CODE, snapshot


def _cites(evidence, citations):
    return any(cited.path == place["path"] and cited.start_line <= place["start_line"]
               and place["end_line"] <= cited.end_line for cited in citations for place in evidence)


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
                    answer = tool(question["operation"], files)
                    yield {
                        "repository": version["repository"], "variant": version["variant"],
                        "commit": version["commit"], "operation": question["operation"], "tool": name, "run": run,
                        "expected": question["present"], "answer": answer.present, "score": answer.score,
                        "citations": [cited._asdict() for cited in answer.citations],
                        "citation_correct": _cites(question["evidence"], answer.citations), "error": answer.error,
                    }
