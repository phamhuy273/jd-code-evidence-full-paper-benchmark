import pytest

from repo_evidence.analysis.statistics import bootstrap_interval, cohen_kappa, holm, sign_flip_p


def test_bootstrap_resamples_repositories():
    same = {f"K{i}": {"JWT": True, "HTTP": True} for i in range(10)}
    assert bootstrap_interval(same) == (1.0, 1.0, 1.0)
    mixed = {f"K{i}": {"JWT": i < 5, "HTTP": i < 5} for i in range(10)}
    estimate, low, high = bootstrap_interval(mixed)
    assert estimate == 0.5 and low <= 0.2 and high >= 0.8
    assert bootstrap_interval(mixed, mixed) == (0.0, 0.0, 0.0)


def test_sign_flip_test():
    better = {f"K{i}": {"JWT": True} for i in range(12)}
    worse = {f"K{i}": {"JWT": False} for i in range(12)}
    assert sign_flip_p(better, worse) < 0.01
    assert sign_flip_p(better, better) == 1.0
    with pytest.raises(ValueError):
        sign_flip_p(better, {"K1": {"JWT": True}})


def test_holm_is_monotone():
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03}) == pytest.approx({"a": 0.03, "c": 0.06, "b": 0.06})


def test_kappa():
    assert cohen_kappa(["CÓ", "KHÔNG"], ["CÓ", "KHÔNG"]) == 1.0
    assert cohen_kappa(["CÓ", "CÓ", "KHÔNG", "KHÔNG"], ["CÓ", "KHÔNG", "CÓ", "KHÔNG"]) == 0.0
    assert cohen_kappa(["CÓ", "CÓ"], ["CÓ", "CÓ"]) is None
