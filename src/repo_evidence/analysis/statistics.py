"""Repository-level uncertainty for paired comparisons. Outcomes map repository -> case -> 0 or 1."""

from collections import Counter
from random import Random


def _differences(first, second):
    if second is None:
        return [[float(value) for value in cases.values()] for _, cases in sorted(first.items())]
    if {k: set(v) for k, v in first.items()} != {k: set(v) for k, v in second.items()}:
        raise ValueError("Compared methods must cover the same cases.")
    return [[float(value) - second[repository][case] for case, value in cases.items()]
            for repository, cases in sorted(first.items())]


def _mean(clusters):
    return sum(map(sum, clusters)) / sum(map(len, clusters))


def bootstrap_interval(first, second=None, samples=10000, seed=2027):
    """Return the estimate and its 95% percentile interval, resampling whole repositories."""
    clusters = _differences(first, second)
    random = Random(seed)
    means = sorted(_mean(random.choices(clusters, k=len(clusters))) for _ in range(samples))
    return _mean(clusters), means[int(0.025 * samples)], means[int(0.975 * samples) - 1]


def sign_flip_p(first, second, samples=10000, seed=2027):
    """Paired randomization test that swaps the two methods within whole repositories."""
    totals = [sum(cluster) for cluster in _differences(first, second)]
    observed = abs(sum(totals))
    random = Random(seed)
    extreme = sum(abs(sum(total * random.choice((-1, 1)) for total in totals)) >= observed - 1e-9 for _ in range(samples))
    return (extreme + 1) / (samples + 1)


def holm(p_values):
    adjusted, running = {}, 0.0
    for rank, (name, p) in enumerate(sorted(p_values.items(), key=lambda item: item[1])):
        running = max(running, min(1.0, p * (len(p_values) - rank)))
        adjusted[name] = running
    return adjusted


def cohen_kappa(first, second):
    """Return None when both annotators used one same label, where kappa is undefined."""
    if len(first) != len(second) or not first:
        raise ValueError("Kappa needs two equally long, non-empty label lists.")
    total = len(first)
    observed = sum(a == b for a, b in zip(first, second)) / total
    left, right = Counter(first), Counter(second)
    expected = sum(left[label] * right[label] for label in left) / total ** 2
    return None if expected == 1 else (observed - expected) / (1 - expected)
