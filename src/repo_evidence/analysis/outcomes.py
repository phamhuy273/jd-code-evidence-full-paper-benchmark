"""Turn saved records into outcomes that can be compared between two versions of each repository."""


def outcomes(records, tool, variant, value="claimed", run=0):
    """Return repository -> operation -> 0 or 1.

    "claimed" is a yes answer; "correct" agrees with the expected answer; "cited" is a yes
    answer that cites real evidence. A failed answer counts as none of the three.
    """
    measures = {
        "claimed": lambda record: record["answer"] is True,
        "correct": lambda record: record["answer"] is record["expected"],
        "cited": lambda record: record["answer"] is True and record["citation_correct"],
    }
    chosen = {}
    for record in records:
        if (record["tool"], record["variant"], record["run"]) == (tool, variant, run):
            chosen.setdefault(record["repository"], {})[record["operation"]] = int(measures[value](record))
    if not chosen:
        raise ValueError(f"No records for {tool} on {variant}, run {run}.")
    return chosen
