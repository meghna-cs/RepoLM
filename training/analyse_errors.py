"""Error analysis from real predictions.

  python -m training.analyse_errors                    validation errors of the current model
  python -m training.analyse_errors --source original  the ORIGINAL model on its original hold-out

Writes CSV files and summary.json to data/results/errors_<source>/.
"""
import argparse
import csv
import json
import sys
from collections import Counter

import numpy as np

import config
from backend.classification import classify, load_model, prepare_records, url_hash
from backend.preprocessing import clean_body
from training.collect_data import holdout_repositories, read_jsonl


def _write_csv(path, rows, fields):
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({k: safe(row.get(k, "")) for k in fields} for row in rows)


def _distinctive(texts, others, limit=12):
    """Words found in a larger share of `texts` than of `others`."""
    def share(docs):
        counts = Counter()
        for doc in docs:
            counts.update({w for w in doc.lower().split() if w.isalpha() and len(w) > 3})
        return {w: n / max(1, len(docs)) for w, n in counts.items()}

    mine, rest = share(texts), share(others)
    return [w for w in sorted(mine, key=lambda w: (rest.get(w, 0) - mine[w], w))[:limit]]


def _diagnostics(rows, training, pipeline):
    vocabulary_step = pipeline.named_steps["tfidf"] if pipeline else None
    words = dict(vocabulary_step.transformer_list)["word"] if hasattr(vocabulary_step, "transformer_list") \
        else vocabulary_step
    analyse = words.build_analyzer() if words is not None and words.analyzer == "word" else None

    def describe(subset):
        if not subset:
            return {"count": 0}
        lengths = [len(r["text"].split()) for r in subset]
        return {"count": len(subset), "by_repository": dict(Counter(r["repo"] for r in subset)),
                "median_words": float(np.median(lengths)),
                "very_short_share": round(sum(n < 20 for n in lengths) / len(subset), 3),
                "top_original_labels": dict(Counter(l for r in subset for l in r["labels"]).most_common(8))}

    out = {}
    for category in sorted({r["actual"] for r in rows}):
        evaluated = [r for r in rows if r["actual"] == category]
        trained = [r for r in training if r["actual"] == category]
        entry = {"training": describe(trained), "evaluated": describe(evaluated),
                 "distinctive_words_training": _distinctive(
                     [r["text"] for r in trained], [r["text"] for r in training if r["actual"] != category]),
                 "distinctive_words_evaluated": _distinctive(
                     [r["text"] for r in evaluated], [r["text"] for r in rows if r["actual"] != category])}
        if analyse:
            coverage = []
            for r in evaluated:
                tokens = analyse(r["text"])
                if tokens:
                    coverage.append(sum(t in words.vocabulary_ for t in tokens) / len(tokens))
            entry["known_vocabulary_share"] = round(float(np.mean(coverage)), 3) if coverage else None
        out[category] = entry
    return out


def write_report(rows, folder, pipeline=None, training=()):
    """rows: dicts with url, repo, title, labels, text, actual, predicted, score."""
    folder.mkdir(parents=True, exist_ok=True)
    fields = ["actual", "predicted", "score", "repo", "title", "original_labels", "url"]
    wrong = sorted((r for r in rows if r["actual"] != r["predicted"]), key=lambda r: -(r["score"] or 0))
    wrong = [{**r, "original_labels": "; ".join(r["labels"])} for r in wrong]
    _write_csv(folder / "misclassified.csv", wrong, fields)
    _write_csv(folder / "false_positives.csv", sorted(wrong, key=lambda r: r["predicted"]), fields)
    _write_csv(folder / "false_negatives.csv", sorted(wrong, key=lambda r: r["actual"]), fields)
    pairs = [{"actual": a, "predicted": p, "count": n}
             for (a, p), n in Counter((r["actual"], r["predicted"]) for r in wrong).most_common()]
    _write_csv(folder / "confused_pairs.csv", pairs, ["actual", "predicted", "count"])
    repository, cross = [], []
    for repo in sorted({r["repo"] for r in rows}):
        mine = [r for r in rows if r["repo"] == repo]
        repository.append({"repo": repo, "support": len(mine),
                           "accuracy": round(sum(r["actual"] == r["predicted"] for r in mine) / len(mine), 3)})
        for category in sorted({r["actual"] for r in mine}):
            subset = [r for r in mine if r["actual"] == category]
            cross.append({"repo": repo, "category": category, "support": len(subset),
                          "recall": round(sum(r["predicted"] == category for r in subset) / len(subset), 3)})
    _write_csv(folder / "by_repository.csv", repository, ["repo", "support", "accuracy"])
    _write_csv(folder / "by_repository_and_category.csv", cross, ["repo", "category", "support", "recall"])
    classes = sorted({r["actual"] for r in rows} | {r["predicted"] for r in rows})
    example = lambda r: {k: r[k] for k in ("title", "url", "repo", "actual", "predicted", "score", "labels")}
    summary = {
        "evaluated": len(rows), "errors": len(wrong), "confused_pairs": pairs[:12],
        "by_repository": repository, "by_repository_and_category": cross,
        "classes": {c: {"false_positives": sum(r["predicted"] == c for r in wrong),
                        "false_negatives": sum(r["actual"] == c for r in wrong),
                        "false_positive_examples": [example(r) for r in wrong if r["predicted"] == c][:8],
                        "false_negative_examples": [example(r) for r in wrong if r["actual"] == c][:8]}
                    for c in classes},
        "diagnostics": _diagnostics(rows, list(training), pipeline),
    }
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def original_model():
    """The saved model from the original pipeline, wherever it currently is."""
    for path in (config.MODEL_PATH.with_name("classifier_baseline.joblib"), config.MODEL_PATH):
        if path.exists():
            bundle = load_model(path)
            if bundle and "methodology_version" not in bundle:
                return bundle
    return None


def predict_rows(rows, bundle):
    drafts = [{"title": r.get("title", ""), "body": r.get("body", ""), "html_url": r["url"]} for r in rows]
    return [{"url": r["url"], "repo": r["repo"], "title": r.get("title", ""), "labels": r.get("labels", []),
             "text": r["text"], "actual": r["category"], "predicted": p["category"], "score": p["score"]}
            for r, p in zip(rows, classify(drafts, bundle))]


def original_holdout(bundle):
    """Rebuild the original hold-out: previous hold-out repositories, not used in training."""
    rows = prepare_records(read_jsonl(config.RAW_PATH))[0]
    repos = {r.lower() for r in holdout_repositories(config.EVALUATION_PATH)}
    test = [r for r in rows if r["repo"].lower() in repos and url_hash(r["url"]) not in bundle["training_hashes"]]
    train = [{**r, "actual": r["category"], "labels": r.get("labels", [])}
             for r in rows if url_hash(r["url"]) in bundle["training_hashes"]]
    return test, train


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", choices=["validation", "original"], default="validation")
    args = parser.parse_args()
    folder = config.EVALUATION_PATH.parent / f"errors_{args.source}"
    if args.source == "original":
        bundle = original_model()
        if not bundle:
            sys.exit("The original model was not found (models/classifier.joblib from your first training run). "
                     "It must have been created with the same scikit-learn version.")
        test, train = original_holdout(bundle)
        if not test:
            sys.exit("No original hold-out records found in data/training/dataset.raw.jsonl.")
        expected = bundle["evaluation"]["test_size"]
        if len(test) != expected:
            print(f"Note: rebuilt hold-out has {len(test)} records, the original had {expected}.")
        summary = write_report(predict_rows(test, bundle), folder, bundle["pipeline"], train)
    else:
        bundle = load_model(config.MODEL_PATH)
        if not bundle or "oof" not in bundle:
            sys.exit("Train the improved model first: python -m training.train_models")
        summary = write_report(bundle["oof"], folder, bundle["pipeline"], bundle["oof"])
    print(f"{summary['errors']} errors in {summary['evaluated']} issues. Files are in {folder}")
    for pair in summary["confused_pairs"][:6]:
        print(f"  actual {pair['actual']} -> predicted {pair['predicted']}: {pair['count']}")
