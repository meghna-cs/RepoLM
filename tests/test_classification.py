import pytest

from backend.classification import InsufficientData, classify, load_model, prepare_records, train
from tests.conftest import training_records


def test_dataset_quality_and_deduplication():
    records = training_records()
    records += [dict(records[0]), {"url": "u", "title": "x", "labels": ["weird"]},
                {"url": "v", "title": "y", "labels": ["bug", "question"]}]
    rows, quality = prepare_records(records)
    assert quality["collected"] == len(records) and quality["trainable"]
    assert quality["exact_duplicates_removed"] >= 1 and quality["skipped_conflicting_labels"] == 1
    assert quality["unsupported_labels"]["weird"] == 1 and len(rows) == quality["usable"]


def test_insufficient_data():
    with pytest.raises(InsufficientData):
        train(training_records(5))


def test_training_prediction_and_reload(tmp_path):
    path = tmp_path / "model.joblib"
    bundle = train(training_records(), path)
    evaluation = bundle["evaluation"]
    assert set(evaluation["models"]) == {"Dummy baseline", "Multinomial Naive Bayes", "Logistic Regression"}
    assert evaluation["selected_model"] != "Dummy baseline"
    assert sum(map(sum, evaluation["models"]["Logistic Regression"]["confusion_matrix"])) == evaluation["test_size"]
    result = classify([{"title": "crash traceback exception", "body": "", "html_url": ""}], load_model(path))[0]
    assert result["method"] == "ml_model" and 0 <= result["score"] <= 1 and result["terms"]


def test_fallback_is_labelled():
    labelled, guessed, unknown = classify([
        {"title": "x", "body": "", "labels": ["bug"]}, {"title": "App crashes", "body": "", "labels": []},
        {"title": "hello", "body": "", "labels": []}])
    assert labelled["method"] == "github_label"
    assert guessed["method"] == "heuristic" and guessed["score"] is None
    assert unknown["category"] == "Unclassified"
