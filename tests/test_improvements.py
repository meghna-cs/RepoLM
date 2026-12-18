"""Regression tests for the group-aware methodology, error analysis, collector and final test."""
import json

import joblib
import pytest

import config
from backend import experiments
from backend.classification import classify, train
from backend.preprocessing import map_labels
from tests.conftest import training_records

HOLDOUT, FRESH = "test/old", "test/fresh"


def records(repos=("test/a", "test/b", "test/c"), per_class=40, prefix=""):
    out = training_records(per_class)
    for i, r in enumerate(out):
        r.update(repo=repos[i % len(repos)], url=r["url"] + prefix + repos[i % len(repos)],
                 title=r["title"] + prefix, body=r["body"] + "".join(f" {prefix}{i * k}" for k in (31, 57, 91) if prefix))
    return out


def write(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def test_validation_folds_never_share_a_repository():
    for count in (2, 5, 9):
        groups = [f"r{i % count}" for i in range(180)]
        folds, method = experiments.splits(["a", "b", "c"] * 60, groups)
        assert "repository" in method
        for train_index, valid_index in folds:
            assert not {groups[i] for i in train_index} & {groups[i] for i in valid_index}


def test_single_repository_is_reported_as_optimistic():
    assert "WARNING" in experiments.splits(["a", "b"] * 20, ["only"] * 40)[1]


def test_vectoriser_is_fitted_on_training_data_only():
    model = experiments.fit("Logistic Regression", {"features": "word_1_1", "min_df": 1, "C": 1, "class_weight": "none"},
                            ["alpha beta", "gamma delta", "alpha gamma", "beta delta"], ["x", "y", "x", "y"])
    assert "validationonly" not in model.named_steps["tfidf"].vocabulary_


@pytest.mark.parametrize("features", ["word_1_1", "word_1_2", "char_3_5", "word_char"])
def test_every_feature_set_predicts_and_explains(features):
    rows = records()
    texts = [r["title"] + " " + r["body"] for r in rows]
    labels = [map_labels(r["labels"])[0] for r in rows]
    pipeline = experiments.fit("Logistic Regression",
                               {"features": features, "min_df": 2, "C": 1, "class_weight": "sqrt_balanced"}, texts, labels)
    result = classify([{"title": "crash traceback exception", "body": "", "html_url": ""}],
                      {"pipeline": pipeline, "name": "lr", "classes": sorted(set(labels))})[0]
    assert result["category"] in labels and not any("__" in t for t in result["terms"])


def test_excluded_repositories_are_not_trained_on():
    evaluation = train(records(("test/a", "test/b", HOLDOUT)), exclude_repos=[HOLDOUT])["evaluation"]
    assert HOLDOUT not in evaluation["by_repository"] and HOLDOUT not in evaluation["quality"]["sources"]
    assert all(not f["shared_repositories"] for f in evaluation["folds"])


def test_uncertain_and_security_predictions_require_review():
    rows = records()
    for r in rows[::3]:
        r["labels"] = ["security"]
    bundle = train(rows)
    unknown, security = classify([{"title": "zzz qqq", "body": "", "html_url": ""},
                                  {"title": "add support option", "body": "possible XSS vulnerability", "html_url": ""}], bundle)
    assert unknown["review_required"] and unknown["review_reasons"]
    assert security["category"] == "Security" or any("security" in x for x in security["review_reasons"])


def test_new_label_aliases_and_overrides():
    assert map_labels(["bug :beetle:"])[0] == "Bug Report"
    assert map_labels(["area: security"])[0] == "Security"
    assert map_labels(["I-slow"])[0] is None
    assert map_labels(["I-slow"], {"I-slow": "Performance"})[0] == "Performance"
    assert map_labels(["debugging"])[0] is None


def test_collector_freezes_holdout_uses_quotas_and_can_check_labels(tmp_path):
    from training.collect_data import collect, read_jsonl
    calls = []

    class Client:
        def get_labels(self, repo):
            return ["bug", "security", "misc"]

        def fetch_issues(self, repo, limit, state, labels=None):
            calls.append((repo, labels, limit))
            return [{"html_url": f"https://github.com/{repo}/issues/{labels}", "title": "t", "body": "b",
                     "labels": [labels]}], None

    raw = tmp_path / "raw.jsonl"
    write(raw, [{"url": "u", "repo": "o/old", "title": "kept", "body": "", "labels": ["bug"]}])
    collect(Client(), ["o/old", "o/new"], raw_path=raw, frozen=["o/old"], log=lambda m: None, check_only=True)
    assert not calls
    collect(Client(), ["o/old", "o/new"], raw_path=raw, frozen=["o/old"], log=lambda m: None)
    assert {c[0] for c in calls} == {"o/new"} and ("o/new", "security", 200) in calls
    assert read_jsonl(raw)[0]["title"] == "kept" and len(read_jsonl(raw)) == 3


def test_upgrade_path_baseline_errors_and_fresh_test(tmp_path, monkeypatch):
    """An original-format model is preserved, analysed and compared on unseen repositories."""
    from training import analyse_errors, final_evaluation, train_models
    for name, file in (("RAW_PATH", "raw.jsonl"), ("MODEL_PATH", "classifier.joblib"),
                       ("EVALUATION_PATH", "evaluation.json"), ("FINAL_TEST_PATH", "final.jsonl"),
                       ("SOURCES_PATH", "sources.json")):
        monkeypatch.setattr(config, name, tmp_path / file)
    config.SOURCES_PATH.write_text(json.dumps({"final_test_repositories": [FRESH]}))
    development, holdout = records(("test/a", "test/b")), records((HOLDOUT,), 20, "old")
    write(config.RAW_PATH, development + holdout)
    original = train(development)
    original.pop("methodology_version")
    original["evaluation"].pop("methodology_version")
    original["evaluation"]["test_size"] = 60
    original["evaluation"]["split"] = f"repository-group hold-out: test repositories are unseen in training ({HOLDOUT})"
    joblib.dump(original, config.MODEL_PATH)
    config.EVALUATION_PATH.write_text(json.dumps(original["evaluation"]))

    test, seen = analyse_errors.original_holdout(analyse_errors.original_model())
    assert len(test) == 60 and {r["repo"] for r in test} == {HOLDOUT} and seen

    paths = (config.RAW_PATH, config.MODEL_PATH, config.EVALUATION_PATH)
    first = train_models.run(*paths)
    assert first["excluded_repositories"] == sorted([FRESH, HOLDOUT])
    baseline = tmp_path / "evaluation_baseline.json"
    saved = baseline.read_text()
    train_models.run(*paths)
    assert baseline.read_text() == saved and analyse_errors.original_model()
    for name in ("misclassified", "false_positives", "false_negatives", "confused_pairs", "by_repository",
                 "by_repository_and_category"):
        assert (tmp_path / "errors_validation" / f"{name}.csv").exists()

    write(config.FINAL_TEST_PATH, records((FRESH,), 25, "new") + development[:5])
    final_evaluation.main()
    result = json.loads((tmp_path / "final_evaluation.json").read_text())
    fresh = result["fresh_test"]
    assert fresh["original"]["size"] == fresh["improved"]["size"] <= 75
    assert list(fresh["improved"]["by_repository"]) == [FRESH]
    assert result["previous_holdout"]["improved"]["size"] == 60
    final_evaluation.main()
    assert json.loads((tmp_path / "final_evaluation.json").read_text())["run_count"] == 2


def test_model_report_endpoint(client, tmp_path):
    empty = client.get("/api/model/report").json
    assert empty["improved"] is None and empty["reported"]["models"]["Logistic Regression"]["macro_f1"] == 0.514
    write(tmp_path / "raw.jsonl", records())
    assert client.post("/api/model/train", json={}).status_code == 200
    report = client.get("/api/model/report").json
    assert report["improved"]["methodology_version"] == 2 and report["errors"]["validation"]["evaluated"] > 0
