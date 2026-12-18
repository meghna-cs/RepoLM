"""Issue classification: dataset preparation, training, evaluation and prediction."""
import hashlib
import re
from collections import Counter
from datetime import datetime, timezone

import joblib
import numpy as np
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import (accuracy_score, classification_report, confusion_matrix, f1_score,
                             precision_score, recall_score)
from sklearn.metrics.pairwise import linear_kernel

import config
from backend import experiments
from backend.preprocessing import combine_text, map_labels

SEED = 42


class InsufficientData(ValueError):
    pass


def url_hash(url):
    return hashlib.sha256((url or "").lower().encode()).hexdigest()[:16]


def near_duplicate_mask(texts, threshold=0.92):
    """True for records to keep. Each record is compared with all earlier kept records."""
    if len(texts) < 2:
        return [True] * len(texts)
    matrix = TfidfVectorizer(analyzer="char_wb", ngram_range=(4, 5), max_features=40000).fit_transform(
        [t[:2000] for t in texts])
    keep = np.ones(len(texts), dtype=bool)
    chunk_size = 256
    for start in range(0, len(texts), chunk_size):
        end = min(start + chunk_size, len(texts))
        block = matrix[start:end]
        if start:
            previous = linear_kernel(block, matrix[:start])
        within = linear_kernel(block, block)
        for local in range(end - start):
            i = start + local
            if i == 0:
                continue
            duplicate = (
                start > 0 and np.any(previous[local, keep[:start]] >= threshold)
            ) or (
                local > 0 and np.any(within[local, :local][keep[start:start + local]] >= threshold)
            )
            if duplicate:
                keep[i] = False
    return keep.tolist()


def prepare_records(raw):
    """Map labels, deduplicate and describe data quality. Returns (usable, quality report)."""
    stats = Counter()
    unsupported = Counter()
    rows, seen_urls, seen_texts = [], set(), set()
    for record in raw:
        stats["collected"] += 1
        stats["missing_title"] += not record.get("title")
        stats["missing_body"] += not (record.get("body") or "").strip()
        category, status = map_labels(record.get("labels"))
        if status != "mapped":
            stats["skipped_conflicting_labels" if status == "conflict" else "skipped_no_mapped_label"] += 1
            if status == "unmapped":
                unsupported.update(record.get("labels") or ["(no labels)"])
            continue
        text = combine_text(record.get("title"), record.get("body"))
        key = re.sub(r"\W+", "", text.lower())
        url = record.get("url") or record.get("html_url") or ""
        if not key or key in seen_texts or (url and url in seen_urls):
            stats["exact_duplicates_removed"] += 1
            continue
        seen_texts.add(key)
        seen_urls.add(url)
        rows.append({**record, "url": url, "category": category, "text": text})
    mask = near_duplicate_mask([r["text"] for r in rows])
    stats["near_duplicates_removed"] = len(mask) - sum(mask)
    rows = [r for r, k in zip(rows, mask) if k]
    counts = Counter(r["category"] for r in rows)
    supported = sorted(c for c, n in counts.items() if n >= config.MIN_EXAMPLES_PER_CLASS)
    usable = [r for r in rows if r["category"] in supported]
    repos = sorted({r.get("repo", "?") for r in usable})
    quality = {
        "collected": stats["collected"], "usable": len(usable),
        "class_distribution": dict(counts.most_common()), "supported_categories": supported,
        "categories_below_minimum": {c: n for c, n in counts.items() if c not in supported},
        "minimum_per_class": config.MIN_EXAMPLES_PER_CLASS,
        "missing_title": stats["missing_title"], "missing_body": stats["missing_body"],
        "repositories": len(repos), "sources": repos,
        "exact_duplicates_removed": stats["exact_duplicates_removed"],
        "near_duplicates_removed": stats["near_duplicates_removed"],
        "skipped_no_mapped_label": stats["skipped_no_mapped_label"],
        "skipped_conflicting_labels": stats["skipped_conflicting_labels"],
        "unsupported_labels": dict(unsupported.most_common(25)),
        "repository_distribution": {repo: dict(Counter(r["category"] for r in usable if r.get("repo", "?") == repo))
                                    for repo in repos},
        "resolved_by_precedence": dict(Counter(
            r["category"] for r in usable
            if len({map_labels([l])[0] for l in r.get("labels", [])} - {None}) > 1)),
        "trainable": len(supported) >= 2 and len(usable) >= config.MIN_TOTAL_EXAMPLES,
    }
    return usable, quality


def _metrics(actual, predicted, classes):
    report = classification_report(actual, predicted, labels=classes, output_dict=True, zero_division=0)
    average = dict(labels=classes, zero_division=0)
    return {
        "accuracy": float(accuracy_score(actual, predicted)),
        "macro_f1": float(f1_score(actual, predicted, average="macro", **average)),
        "weighted_f1": float(f1_score(actual, predicted, average="weighted", **average)),
        "precision": float(precision_score(actual, predicted, average="macro", **average)),
        "recall": float(recall_score(actual, predicted, average="macro", **average)),
        "per_class": {c: {k: report[c][k] for k in ("precision", "recall", "f1-score", "support")} for c in classes},
        "confusion_matrix": confusion_matrix(actual, predicted, labels=classes).tolist(),
    }


def repository_performance(actual, predicted, repos):
    """Per repository: macro F1 covers only the categories that repository actually contains."""
    out = {}
    for repo in sorted(set(repos)):
        idx = [i for i, r in enumerate(repos) if r == repo]
        y, p = [actual[i] for i in idx], [predicted[i] for i in idx]
        present = sorted(set(y))
        metrics = _metrics(y, p, present)
        out[repo] = {"support": len(idx), "accuracy": metrics["accuracy"], "macro_f1": metrics["macro_f1"],
                     "categories": {c: {"support": int(metrics["per_class"][c]["support"]),
                                        "recall": metrics["per_class"][c]["recall"],
                                        "f1": metrics["per_class"][c]["f1-score"]} for c in present}}
    return out


def train(raw, model_path=None, exclude_repos=(), grid="quick"):
    """Select by repository-group cross-validation and fit on the development pool.

    Repositories in exclude_repos (previous hold-out and final test) are never used.
    """
    excluded = {r.lower() for r in exclude_repos}
    rows, quality = prepare_records([r for r in raw if r.get("repo", "?").lower() not in excluded])
    if not quality["trainable"]:
        raise InsufficientData(
            f"Not enough labelled data: {quality['usable']} usable examples in {len(quality['supported_categories'])} "
            f"categories. Need at least {config.MIN_TOTAL_EXAMPLES} examples and 2 categories with "
            f"{config.MIN_EXAMPLES_PER_CLASS}+ each. Collect more data.")
    texts = [r["text"] for r in rows]
    labels = [r["category"] for r in rows]
    groups = [r.get("repo", "?") for r in rows]
    classes = sorted(set(labels))
    search = experiments.search(texts, labels, groups, grid)
    results, fitted = {}, {}
    for name, best in search["best"].items():
        predicted = [best["predictions"][i] for i in search["evaluated"]]
        actual = [labels[i] for i in search["evaluated"]]
        results[name] = {**_metrics(actual, predicted, classes), "params": best["params"],
                         "cv_macro_f1": best["score"], "cv_std": best["std"]}
        fitted[name] = experiments.fit(name, best["params"], texts, labels)
    selected = max((n for n in results if n != "Dummy baseline"), key=lambda n: results[n]["cv_macro_f1"])
    best = search["best"][selected]
    evaluated = search["evaluated"]
    actual = [labels[i] for i in evaluated]
    predicted = [best["predictions"][i] for i in evaluated]
    scores = [best["scores"][i] for i in evaluated]
    threshold, curve = experiments.review_threshold(actual, predicted, scores)
    repos = [groups[i] for i in evaluated]
    rare = {c: len({g for l, g in zip(labels, groups) if l == c}) for c in classes}
    evaluation = {
        "methodology_version": 2,
        "trained_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "selected_model": selected, "classes": classes, "train_size": len(rows), "test_size": len(evaluated),
        "split": search["method"] + ". These are validation scores used to choose the model, not a test score",
        "selection_rule": f"highest pooled out-of-fold macro F1 over {search['combinations']} combinations ({grid} grid)",
        "folds": search["folds"], "leaderboard": search["leaderboard"],
        "by_repository": repository_performance(actual, predicted, repos),
        "excluded_repositories": sorted(exclude_repos),
        "single_repository_categories": [c for c, n in rare.items() if n < 2],
        "review_threshold": threshold, "review_curve": curve,
        "models": results, "quality": quality, "sklearn_version": sklearn.__version__,
    }
    bundle = {"pipeline": fitted[selected], "name": selected, "classes": classes, "methodology_version": 2,
              "review_threshold": threshold, "trained_at": evaluation["trained_at"],
              "sklearn_version": sklearn.__version__, "training_hashes": {url_hash(r["url"]) for r in rows},
              "evaluation": evaluation,
              "oof": [{"url": rows[i]["url"], "repo": groups[i], "title": rows[i].get("title", ""),
                       "labels": rows[i].get("labels", []), "text": texts[i], "actual": labels[i],
                       "predicted": best["predictions"][i], "score": best["scores"][i]} for i in evaluated]}
    if model_path:
        model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, model_path)
    return bundle


def load_model(path):
    """Only load model files you trained yourself: joblib files can execute code when loaded."""
    try:
        bundle = joblib.load(path)
        return bundle if bundle.get("sklearn_version") == sklearn.__version__ else None
    except Exception:
        return None


_SECURITY_HINT = re.compile(r"\b(vulnerabilit\w+|CVE-\d{4}-\d+|XSS|SQL injection|remote code execution)\b", re.I)

_RULES = [
    ("Documentation", r"\b(docs?|documentation|typo|readme|docstring)\b"),
    ("Performance", r"\b(slow|performance|memory leak|latency|takes forever)\b"),
    ("Bug Report", r"\b(crash\w*|error|exception|traceback|broken|fails?|failed|bug|regression|not working)\b"),
    ("Feature Request", r"\b(feature|please add|support for|allow|would be (nice|great)|enhancement|ability to)\b"),
    ("Question / Support", r"(\bhow (do|can|to)\b|\bis it possible\b|\?\s*$)"),
]


def heuristic_category(issue):
    """Used only when there is no trained model."""
    category, status = map_labels(issue.get("labels"))
    if status == "mapped":
        return {"category": category, "method": "github_label", "score": None, "alternatives": [],
                "terms": [l for l in issue["labels"] if map_labels([l])[0]], "low_confidence": False}
    for field in (issue.get("title", ""), (issue.get("body") or "")[:600]):
        for name, pattern in _RULES:
            found = re.search(pattern, field, re.I)
            if found:
                return {"category": name, "method": "heuristic", "score": None, "alternatives": [],
                        "terms": [found.group(0).strip()], "low_confidence": True}
    return {"category": "Unclassified", "method": "heuristic", "score": None, "alternatives": [],
            "terms": [], "low_confidence": True}


def classify(issues, bundle=None):
    if not bundle:
        return [heuristic_category(i) for i in issues]
    if not issues:
        return []
    pipeline = bundle["pipeline"]
    vectorizer, model = pipeline.named_steps["tfidf"], pipeline.named_steps["model"]
    matrix = vectorizer.transform([combine_text(i["title"], i.get("body")) for i in issues])
    probabilities = model.predict_proba(matrix)
    features = vectorizer.get_feature_names_out()
    word_features = np.array([not f.startswith("char__") for f in features])
    threshold = bundle.get("review_threshold", config.LOW_CONFIDENCE)
    names = [str(c) for c in model.classes_]
    if hasattr(model, "coef_"):
        weights = model.coef_
        if weights.shape[0] == 1:
            weights = np.vstack([-weights[0], weights[0]])
    else:
        log_prob = model.feature_log_prob_
        weights = log_prob - log_prob.mean(axis=0)
    output = []
    for row, probs in enumerate(probabilities):
        order = np.argsort(probs)[::-1]
        best = order[0]
        vector = matrix[row]
        contribution = vector.data * weights[best][vector.indices]
        ranked = [vector.indices[i] for i in np.argsort(contribution)[::-1] if contribution[i] > 0]
        top = [str(features[j]).removeprefix("word__") for j in ranked if word_features[j]][:6]
        known_words = int(word_features[vector.indices].sum())
        reasons = []
        if probs[best] < threshold:
            reasons.append(f"model score {probs[best]:.0%} is below the review threshold of {threshold:.0%}")
        if len(order) > 1 and probs[best] - probs[order[1]] < 0.10:
            reasons.append(f"{names[best]} and {names[order[1]]} score almost the same")
        if known_words < 3:
            reasons.append("the text contains very few words the model has seen")
        if "Security" in names and names[best] != "Security":
            text = f"{issues[row]['title']} {issues[row].get('body') or ''}"
            if probs[names.index("Security")] >= 0.2 or _SECURITY_HINT.search(text[:5000]):
                reasons.append("possible security topic: check manually even though another category scored higher")
        output.append({
            "category": names[best], "method": "ml_model", "model": bundle["name"],
            "score": round(float(probs[best]), 3),
            "alternatives": [{"category": names[i], "score": round(float(probs[i]), 3)} for i in order[1:4]],
            "terms": top,
            "low_confidence": bool(probs[best] < config.LOW_CONFIDENCE or known_words < 3),
            "review_required": bool(reasons), "review_reasons": reasons,
            "seen_in_training": url_hash(issues[row].get("html_url")) in bundle.get("training_hashes", set()),
        })
    return output
