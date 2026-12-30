"""Turn saved records into outcomes that can be compared between two versions of each repository."""


MEASURES = {
    # An answer without a readable decision counts as none of these; report error_rates beside them.
    "claimed": lambda record: record["answer"] is True,
    "unsupported": lambda record: record["answer"] is True and not record["citations"],
    "abstained": lambda record: record["abstained"],
    "correct": lambda record: record["answer"] is record["expected"],
    "cited": lambda record: record["answer"] is True and record["citation_coverage"] >= 0.5,
}


def outcomes(records, tool, variant, value="claimed"):
    """Return repository -> operation -> share of runs in which the measure holds."""
    runs = {}
    for record in records:
        if (record["tool"], record["variant"]) == (tool, variant):
            (runs.setdefault(record["repository"], {}).setdefault(record["operation"], [])
             .append(MEASURES[value](record)))
    if not runs:
        raise ValueError(f"No records for {tool} on {variant}.")
    return {repository: {operation: sum(values) / len(values) for operation, values in cases.items()}
            for repository, cases in runs.items()}


def error_rates(records, tool):
    """Return variant -> share of answers without a readable decision."""
    found = {}
    for record in records:
        if record["tool"] == tool:
            found.setdefault(record["variant"], []).append(record["answer"] is None)
    return {variant: sum(values) / len(values) for variant, values in found.items()}
