"""Compare the original and improved models on repositories neither has ever seen.

  python -m training.collect_data --final-test
  python -m training.final_evaluation

Run this once, after you have stopped changing the model.
"""
import json
import sys

import config
from backend.storage import now
from backend.classification import (_metrics, load_model, prepare_records, repository_performance, url_hash)
from training.analyse_errors import original_holdout, original_model, predict_rows
from training.collect_data import load_sources, read_jsonl


def score(rows, bundle):
    result = predict_rows(rows, bundle)
    actual, predicted = [r["actual"] for r in result], [r["predicted"] for r in result]
    classes = sorted(set(actual) | set(bundle["classes"]))
    return {**_metrics(actual, predicted, classes), "classes": classes, "size": len(rows),
            "by_repository": repository_performance(actual, predicted, [r["repo"] for r in result])}


def fresh_rows(bundles):
    """Test records that are not duplicates (exact or near) of anything a model was trained on."""
    known = read_jsonl(config.RAW_PATH)
    test = read_jsonl(config.FINAL_TEST_PATH)
    configured = {r.lower() for r in load_sources()["final_test_repositories"]}
    urls = {r["url"] for r in test if r["repo"].lower() in configured}
    rows = prepare_records(known + test)[0]
    seen = set().union(*(b["training_hashes"] for b in bundles))
    return [r for r in rows if r["url"] in urls and url_hash(r["url"]) not in seen]


def main():
    improved = load_model(config.MODEL_PATH)
    if not improved or "methodology_version" not in improved:
        sys.exit("Train the improved model first: python -m training.train_models")
    original = original_model()
    models = {"original": original, "improved": improved} if original else {"improved": improved}
    rows = fresh_rows(models.values())
    if len(rows) < 50:
        sys.exit(f"Only {len(rows)} fresh test issues. Run: python -m training.collect_data --final-test")
    path = config.EVALUATION_PATH.parent / "final_evaluation.json"
    previous = config.load_json(path) if path.exists() else None
    output = {"run_count": (previous or {}).get("run_count", 0) + 1, "evaluated_at": now(),
              "fresh_test": {name: score(rows, b) for name, b in models.items()}, "previous_holdout": {}}
    if original:
        old = original_holdout(original)[0]
        unseen = [r for r in old if url_hash(r["url"]) not in improved["training_hashes"]]
        if old and len(unseen) == len(old):
            output["previous_holdout"] = {name: score(old, b) for name, b in models.items()}
    warnings = []
    if output["run_count"] > 1:
        warnings.append(f"This is run {output['run_count']}. If you changed the model after seeing earlier "
                        "results, this test set is no longer fresh.")
    low = [c for c, v in output["fresh_test"]["improved"]["per_class"].items() if v["support"] < 20]
    if low:
        warnings.append("Fewer than 20 test examples, so these scores are unreliable: " + ", ".join(low))
    output["warnings"] = warnings
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    for split in ("fresh_test", "previous_holdout"):
        for name, m in output[split].items():
            print(f"{split:17} {name:9} n={m['size']}  accuracy {m['accuracy']:.3f}  macro F1 {m['macro_f1']:.3f}"
                  f"  weighted F1 {m['weighted_f1']:.3f}")
            for category, v in m["per_class"].items():
                print(f"      {category:20} P {v['precision']:.2f}  R {v['recall']:.2f}  F1 {v['f1-score']:.2f}"
                      f"  n={int(v['support'])}")
    for warning in warnings:
        print("WARNING:", warning)


if __name__ == "__main__":
    main()
