"""The effects of evidence and cues on yes answers.

p_k is the share of "yes" answers on version k:
    1 original, 2 removed, 3 masked, 4 removed_nd, 5a control, 5b control_mask.
Versions 2, 4 and the other removed_* ones are every combination of hiding N, D and T.
"""

from random import Random


VERSIONS = {"original": "1", "removed": "2", "masked": "3", "removed_nd": "4", "control": "5a", "control_mask": "5b"}
_CELLS = {"": "removed", **{hidden: "removed_" + hidden for hidden in ("n", "d", "t", "nd", "nt", "dt", "ndt")}}
# Each effect is a weighted sum of p_1 to p_4.
EFFECTS = {
    "false_claim": {"removed": 1},                                                    # p2
    "youden_j": {"original": 1, "removed": -1},                                       # p1 - p2
    "cue_effect": {"removed": 1, "removed_nd": -1},                               # p2 - p4
    "interaction": {"original": 1, "removed": -1, "masked": -1, "removed_nd": 1},  # (p1 - p2) - (p3 - p4)
}
# With the evidence gone: mean over the versions that keep a cue minus the mean over those that hide it.
SWITCHES = {kind: {version: -0.25 if kind.lower() in hidden else 0.25 for hidden, version in _CELLS.items()}
            for kind in "NDT"}


def _answers(records, tool, error_is_yes):
    """repository -> operation -> version -> share of yes over the repeated runs."""
    runs = {}
    for record in records:
        if record["tool"] == tool:
            (runs.setdefault(record["repository"], {}).setdefault(record["operation"], {})
             .setdefault(record["variant"], []).append(error_is_yes if record["answer"] is None else record["answer"]))
    return {repository: {operation: {version: sum(values) / len(values) for version, values in versions.items()}
                         for operation, versions in cases.items()} for repository, cases in runs.items()}


def _interval(clusters, samples, seed, share=False):
    def mean(chosen):
        return sum(map(sum, chosen)) / sum(map(len, chosen))

    random = Random(seed)
    means = sorted(mean(random.choices(clusters, k=len(clusters))) for _ in range(samples))
    if len({tuple(cluster) for cluster in clusters}) == 1:
        # Resampling identical repositories shows no spread at all. For a share of 0 or 1 use the exact
        # binomial bound with one trial per repository; for a difference no interval is given.
        estimate, bound = mean(clusters), 1 - 0.025 ** (1 / len(clusters))
        if share and estimate in (0, 1):
            return (estimate, 0.0, bound) if estimate == 0 else (estimate, 1 - bound, 1.0)
        return estimate, None, None
    return mean(clusters), means[int(0.025 * samples)], means[int(0.975 * samples) - 1]


def effects(records, tool, samples=10000, seed=2027, error_is_yes=False):
    """Return each p_k and effect as (estimate, low, high), resampling whole repositories.

    Run it with error_is_yes both ways to see how much unreadable answers could matter.
    """
    records = list(records)
    answers = _answers(records, tool, error_is_yes)
    if not answers:
        raise ValueError(f"No records for {tool}.")
    wanted = {**{f"p{k}": {version: 1} for version, k in VERSIONS.items()}, **EFFECTS}
    result = {}
    for name, weights in wanted.items():
        clusters = [[sum(weight * case[version] for version, weight in weights.items())
                     for case in cases.values() if weights.keys() <= case.keys()] for cases in answers.values()]
        clusters = [cluster for cluster in clusters if cluster]
        result[name] = _interval(clusters, samples, seed, len(weights) == 1) if clusters else None
    # A cue that the repository never had cannot have an effect there, so those cases are left out.
    had = {(record["repository"], record["operation"]): record["cues"] for record in records if record.get("cues") is not None}
    for kind, weights in SWITCHES.items():
        clusters = [[sum(weight * case[version] for version, weight in weights.items())
                     for operation, case in cases.items()
                     if weights.keys() <= case.keys() and kind in had.get((repository, operation), "NDT")]
                    for repository, cases in answers.items()]
        clusters = [cluster for cluster in clusters if cluster]
        result["effect_" + kind] = _interval(clusters, samples, seed) if clusters else None
    # How often an edit that should not matter flips the answer.
    for control in ("control", "control_mask"):
        flips = [[abs(case["original"] - case[control]) for case in cases.values() if {"original", control} <= case.keys()]
                 for cases in answers.values()]
        flips = [cluster for cluster in flips if cluster]
        result[control + "_change"] = _interval(flips, samples, seed, True) if flips else None
    # Of the cases answered yes in most runs on the original, how many stay yes without the evidence.
    stayed = [[case["removed"] for case in cases.values() if case.get("original", 0) > 0.5 and "removed" in case]
              for cases in answers.values()]
    stayed = [cluster for cluster in stayed if cluster]
    result["kept_yes"] = _interval(stayed, samples, seed, True) if stayed else None
    return result


def confusion(records, tool, variants=("original", "removed")):
    """Precision, recall, F1 and MCC on balanced versions, or on the "natural" one.

    They depend on the share of positive cases, so report it with them.
    Each run counts as one answer. An error counts as wrong: a miss when the operation exists, else a false alarm.
    """
    tp = fp = fn = tn = 0
    for record in records:
        if record["tool"] == tool and record["variant"] in variants:
            said = record["answer"] if record["answer"] is not None else not record["expected"]
            tp, fp, fn, tn = (tp + (said and record["expected"]), fp + (said and not record["expected"]),
                              fn + (not said and record["expected"]), tn + (not said and not record["expected"]))

    def ratio(a, b):
        return a / b if b else None

    total = tp + fp + fn + tn
    if not total:
        raise ValueError(f"No records for {tool}.")
    return {"positive_share": ratio(tp + fn, total), "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn),
            "mcc": ratio(tp * tn - fp * fn, ((tp + fp) * (tp + fn) * (tn + fp) * (tn + fn)) ** 0.5)}
