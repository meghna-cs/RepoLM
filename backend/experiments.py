"""Model search with repository-group cross-validation. Vectorisers are fitted on training folds only."""
import math
from collections import Counter

import numpy as np
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import LeaveOneGroupOut, StratifiedGroupKFold, StratifiedKFold
from sklearn.naive_bayes import MultinomialNB
from sklearn.pipeline import FeatureUnion, Pipeline

SEED = 42
GRIDS = {
    "quick": {"features": ["word_1_2", "word_char"], "min_df": [2], "C": [1.0, 4.0],
              "class_weight": ["balanced", "sqrt_balanced"], "alpha": [0.1, 0.3]},
    "full": {"features": ["word_1_1", "word_1_2", "char_3_5", "word_char"], "min_df": [2, 5],
             "C": [0.3, 1.0, 4.0], "class_weight": ["none", "sqrt_balanced", "balanced"], "alpha": [0.1, 0.3, 1.0]},
}


def vectorizer(features, min_df):
    def word(top):
        return TfidfVectorizer(ngram_range=(1, top), min_df=min_df, max_df=0.9, sublinear_tf=True,
                               stop_words="english", max_features=30000,
                               token_pattern=r"(?u)\b[A-Za-z_][A-Za-z0-9_.]*[A-Za-z0-9_]\b")

    def char():
        return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=min_df, sublinear_tf=True,
                               max_features=40000)

    if features == "word_char":
        return FeatureUnion([("word", word(2)), ("char", char())])
    return {"word_1_1": lambda: word(1), "word_1_2": lambda: word(2), "char_3_5": char}[features]()


def estimator(name, params, labels):
    if name == "Dummy baseline":
        return DummyClassifier(strategy="most_frequent")
    if name == "Multinomial Naive Bayes":
        return MultinomialNB(alpha=params["alpha"], fit_prior=params["class_weight"] == "none")
    weight = params["class_weight"]
    if weight == "sqrt_balanced":
        counts = Counter(labels)
        weight = {c: math.sqrt(len(labels) / (len(counts) * n)) for c, n in counts.items()}
    elif weight == "none":
        weight = None
    return LogisticRegression(C=params["C"], class_weight=weight, max_iter=3000)


def fit(name, params, texts, labels):
    features = vectorizer(params["features"], params["min_df"])
    try:
        features.fit(texts)
    except ValueError:  # tiny corpora can leave no term above min_df
        features = vectorizer(params["features"], 1).fit(texts)
    model = estimator(name, params, labels).fit(features.transform(texts), labels)
    return Pipeline([("tfidf", features), ("model", model)])


def splits(labels, groups):
    """Folds in which no repository is on both sides, where there are at least two repositories."""
    n_groups = len(set(groups))
    if n_groups >= 2:
        if n_groups <= 6:
            raw = LeaveOneGroupOut().split(labels, labels, groups)
            method = f"leave-one-repository-out cross-validation over {n_groups} repositories"
        else:
            raw = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED).split(labels, labels, groups)
            method = f"5-fold repository-group cross-validation over {n_groups} repositories"
        folds = [(a, b) for a, b in raw if len({labels[i] for i in a}) >= 2 and len(b)]
        if folds:
            return folds, method
    k = max(2, min(5, min(Counter(labels).values())))
    folds = list(StratifiedKFold(n_splits=k, shuffle=True, random_state=SEED).split(labels, labels))
    return folds, ("stratified cross-validation. WARNING: only one repository, so repositories are shared "
                   "between training and validation and scores are optimistic")


def combinations(grid):
    g = GRIDS[grid]
    yield "Dummy baseline", {"features": "word_1_1", "min_df": 2}
    for features in g["features"]:
        for min_df in g["min_df"]:
            base = {"features": features, "min_df": min_df}
            for weight in g["class_weight"]:
                for c in g["C"]:
                    yield "Logistic Regression", {**base, "C": c, "class_weight": weight}
            for alpha in g["alpha"]:
                for weight in ("none", "balanced"):  # "balanced" means uniform class priors for Naive Bayes
                    yield "Multinomial Naive Bayes", {**base, "alpha": alpha, "class_weight": weight}


def search(texts, labels, groups, grid="quick"):
    folds, method = splits(labels, groups)
    classes = sorted(set(labels))
    combos = list(combinations(grid))
    predictions = [dict() for _ in combos]
    scores = [dict() for _ in combos]
    fold_info = []
    for train_index, valid_index in folds:
        x_train = [texts[i] for i in train_index]
        y_train = [labels[i] for i in train_index]
        x_valid = [texts[i] for i in valid_index]
        train_repos = {groups[i] for i in train_index}
        valid_repos = {groups[i] for i in valid_index}
        fold_info.append({"validation_repositories": sorted(valid_repos), "train_size": len(train_index),
                          "validation_size": len(valid_index),
                          "shared_repositories": sorted(train_repos & valid_repos),
                          "categories_missing_from_training": sorted({labels[i] for i in valid_index} - set(y_train))})
        cache = {}
        for n, (name, params) in enumerate(combos):
            key = (params["features"], params["min_df"])
            if key not in cache:
                features = vectorizer(*key)
                try:
                    train_matrix = features.fit_transform(x_train)
                except ValueError:
                    features = vectorizer(key[0], 1)
                    train_matrix = features.fit_transform(x_train)
                cache[key] = (train_matrix, features.transform(x_valid))
            train_matrix, valid_matrix = cache[key]
            model = estimator(name, params, y_train).fit(train_matrix, y_train)
            probabilities = model.predict_proba(valid_matrix)
            for position, i in enumerate(valid_index):
                best = int(np.argmax(probabilities[position]))
                predictions[n][int(i)] = str(model.classes_[best])
                scores[n][int(i)] = float(probabilities[position][best])
    evaluated = sorted(predictions[0])
    actual = [labels[i] for i in evaluated]
    board = []
    for n, (name, params) in enumerate(combos):
        macro = f1_score(actual, [predictions[n][i] for i in evaluated], labels=classes, average="macro",
                         zero_division=0)
        per_fold = [f1_score([labels[i] for i in v], [predictions[n][int(i)] for i in v],
                             labels=sorted({labels[i] for i in v}), average="macro", zero_division=0)
                    for _, v in folds]
        board.append({"model": name, "params": params, "macro_f1": float(macro), "fold_std": float(np.std(per_fold)),
                      "index": n})
    board.sort(key=lambda r: -r["macro_f1"])
    best = {}
    for row in board:
        best.setdefault(row["model"], {"params": row["params"], "score": row["macro_f1"], "std": row["fold_std"],
                                       "predictions": predictions[row["index"]], "scores": scores[row["index"]]})
    return {"best": best, "evaluated": evaluated, "method": method, "folds": fold_info, "combinations": len(combos),
            "leaderboard": [{k: v for k, v in r.items() if k != "index"} for r in board[:15]]}


def review_threshold(actual, predicted, scores, target=0.75):
    """Smallest score threshold at which the automatically accepted predictions reach the target accuracy."""
    curve = []
    for step in range(30, 91, 5):
        threshold = step / 100
        kept = [a == p for a, p, s in zip(actual, predicted, scores) if s >= threshold]
        curve.append({"threshold": threshold, "coverage": len(kept) / max(1, len(actual)),
                      "accuracy": sum(kept) / len(kept) if kept else None})
    chosen = next((c["threshold"] for c in curve
                   if c["accuracy"] is not None and c["accuracy"] >= target and len(actual) * c["coverage"] >= 20), 0.6)
    return chosen, curve
