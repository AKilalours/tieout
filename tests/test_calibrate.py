"""Judge calibration: a judge is trusted only where it agrees with a person's blind labels."""

import json

from evals import calibrate
from evals.compare import available
from tieout.llm import ModelConfig


def test_agreement_and_trust_rule():
    perfect = calibrate.agreement([(1, 1), (3, 3), (5, 5), (2, 2)])
    assert perfect["exact"] == 1.0 and perfect["kappa"] == 1.0 and perfect["trusted"]
    lenient = calibrate.agreement([(1, 5), (2, 5), (3, 5), (1, 4)])  # a judge that likes everything
    assert not lenient["trusted"] and lenient["judge_minus_human"] > 2


def test_only_blind_labels_count(tmp_path):
    (tmp_path / "human-a.json").write_text(json.dumps(
        [{"id": "t1", "kind": "deck_copy", "criterion": "tone", "human": 4, "labeller": "a"}]))
    # Old app rows had no text id and no judge to compare: they cannot be used.
    (tmp_path / "old.json").write_text(json.dumps([{"kind": "deck_copy", "criterion": "tone", "human": 3}]))
    assert [r["id"] for r in calibrate.human_labels(tmp_path)] == ["t1"]


def test_too_few_labels_reports_instead_of_scoring(tmp_path, monkeypatch):
    monkeypatch.setattr(calibrate, "LABELS", tmp_path)
    res = calibrate.main("replay")
    assert "need 30" in res["status"]


def test_missing_models_are_skipped_not_faked(tmp_path, monkeypatch):
    import evals.compare as cmp
    monkeypatch.setattr(cmp, "RECORDINGS", tmp_path)
    assert not available(ModelConfig("http://localhost:11434/v1", "not-pulled:1b"), "replay")
    (tmp_path / "pulled_1b").mkdir()
    assert available(ModelConfig("http://localhost:11434/v1", "pulled:1b"), "replay")


def test_click_through_labels_are_refused(tmp_path, monkeypatch):
    """Dec 17 2026: a first labelling run saved 155 of 160 scores as the slider's starting value.
    Such labels measure the default, not a person, so calibration refuses them."""
    rows = [{"id": f"t{i}", "kind": "deck_copy", "criterion": "tone", "human": 3, "labeller": "x"}
            for i in range(40)]
    (tmp_path / "human-x.json").write_text(json.dumps(rows))
    monkeypatch.setattr(calibrate, "LABELS", tmp_path)
    assert "not read" in calibrate.main("replay")["status"]
