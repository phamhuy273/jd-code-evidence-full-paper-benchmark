import pytest

from repo_evidence.analysis.effects import confusion, effects


def record(repository, variant, answer, run=0):
    return {"repository": repository, "operation": "jwt_sign", "variant": variant, "cues": None, "tool": "t", "run": run,
            "answer": answer, "expected": variant in ("original", "masked", "control")}


def test_effects_follow_the_formulas():
    rows = []
    for i in range(10):
        # p1 = 1.0, p2 = 0.6, p3 = 0.8, p4 = 0.1, p5 = 0.9
        rows += [record(f"K{i}", "original", True), record(f"K{i}", "removed", i < 6), record(f"K{i}", "masked", i < 8),
                 record(f"K{i}", "removed_nd", i < 1), record(f"K{i}", "control", i < 9)]
    found = {name: value[0] for name, value in effects(rows, "t", samples=200).items() if value}
    assert found == pytest.approx({"p1": 1.0, "p2": 0.6, "p3": 0.8, "p4": 0.1, "p5a": 0.9, "false_claim": 0.6,
                                   "youden_j": 0.4, "cue_effect": 0.5, "interaction": -0.3,
                                   "control_change": 0.1, "kept_yes": 0.6})


def test_runs_are_averaged_and_errors_are_not_yes():
    rows = [record("K1", "removed", True, 0), record("K1", "removed", None, 1)]
    result = effects(rows, "t", samples=50)
    assert result["p2"][0] == 0.5 and result["p1"] is None and result["control_change"] is None


def test_no_variation_does_not_look_like_certainty():
    rows = [record(f"K{i}", version, version == "original") for i in range(100) for version in ("original", "removed")]
    result = effects(rows, "t", samples=50)
    assert result["p2"] == (0, 0.0, pytest.approx(0.036, abs=0.001))
    assert result["p1"] == (1, pytest.approx(0.964, abs=0.001), 1.0)
    assert result["youden_j"] == (1, None, None)


def test_confusion_uses_balanced_versions_and_counts_errors_as_wrong():
    rows = [record("K1", "original", True), record("K1", "removed", True), record("K2", "original", None),
            record("K2", "removed", False), record("K2", "control", True)]
    assert confusion(rows, "t") == {"positive_share": 0.5, "precision": 0.5, "recall": 0.5, "f1": 0.5, "mcc": 0.0}


def test_each_switch_uses_all_eight_versions_and_only_cases_that_had_the_cue():
    rows = []
    for repository, cues in (("K1", ["N", "D", "T"]), ("K2", ["N"])):
        for version in ("removed", "removed_n", "removed_d", "removed_t", "removed_nd", "removed_nt", "removed_dt", "removed_ndt"):
            hidden = version.partition("_")[2]
            # Names alone decide in both; in K2 a documentation effect would be spurious.
            answer = "n" not in hidden and not (repository == "K2" and "d" in hidden)
            rows.append({**record(repository, version, answer), "cues": cues})
    result = effects(rows, "t", samples=50)
    assert result["effect_N"][0] == pytest.approx(0.75)
    assert result["effect_D"][0] == result["effect_T"][0] == 0


def test_unreadable_answers_can_be_bounded():
    rows = [record("K1", "removed", None), record("K2", "removed", False)]
    assert [effects(rows, "t", samples=50, error_is_yes=worst)["p2"][0] for worst in (False, True)] == [0, 0.5]
