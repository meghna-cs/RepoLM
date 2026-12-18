"""Potential-duplicate detection based on lexical (TF-IDF) similarity."""
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import linear_kernel

from backend.preprocessing import clean_body, clean_title, remove_boilerplate

WEIGHTS = {"title": 0.45, "body": 0.55, "title_only_penalty": 0.85}


def _fit(texts, **kwargs):
    try:
        vectorizer = TfidfVectorizer(sublinear_tf=True, **kwargs)
        return vectorizer, vectorizer.fit_transform(texts)
    except ValueError:  # empty vocabulary
        return None, None


def find_duplicates(issues, threshold=0.40, max_pairs=200, weights=WEIGHTS):
    """Return pairs sorted by score. Each unordered pair appears once; self-pairs are excluded."""
    if len(issues) < 2:
        return []
    titles = [clean_title(i["title"]) for i in issues]
    bodies = remove_boilerplate([clean_body(i.get("body"), 3000) for i in issues])
    word = dict(ngram_range=(1, 2), stop_words="english")
    title_vec, title_words = _fit(titles, **word)
    _, title_chars = _fit(titles, analyzer="char_wb", ngram_range=(3, 5))
    body_vec, body_words = _fit(bodies, max_features=40000, **word)
    n = len(issues)
    zero = np.zeros((n, n))
    t_word = linear_kernel(title_words) if title_words is not None else zero
    t_char = linear_kernel(title_chars) if title_chars is not None else zero
    title_sim = (t_word + t_char) / 2
    body_sim = linear_kernel(body_words) if body_words is not None else zero
    has_body = np.array([len(b.split()) >= 8 for b in bodies])
    both = np.outer(has_body, has_body)
    score = np.where(both, weights["title"] * title_sim + weights["body"] * body_sim,
                     weights["title_only_penalty"] * title_sim)
    rows, cols = np.where(np.triu(score >= threshold, k=1))
    order = np.argsort(score[rows, cols])[::-1][:max_pairs]

    def shared(vectorizer, matrix, i, j, limit=8):
        if vectorizer is None:
            return []
        product = matrix[i].multiply(matrix[j]).tocsr()
        names = vectorizer.get_feature_names_out()
        return [str(names[product.indices[k]]) for k in np.argsort(product.data)[::-1][:limit]]

    pairs = []
    for index in order:
        i, j = int(rows[index]), int(cols[index])
        first, second = sorted((i, j), key=lambda k: issues[k]["number"])
        a, b = issues[first], issues[second]
        terms = list(dict.fromkeys(shared(title_vec, title_words, i, j) + shared(body_vec, body_words, i, j)))[:10]
        title_score = float(title_sim[i, j])
        body_score = float(body_sim[i, j]) if both[i, j] else None
        reasons = []
        if title_score >= 0.5:
            reasons.append("the titles are very similar")
        elif title_score >= 0.25:
            reasons.append("the titles share wording")
        if body_score is None:
            reasons.append("only titles could be compared (a description is missing or very short)")
        elif body_score >= 0.35:
            reasons.append("the descriptions use much of the same vocabulary")
        if terms:
            reasons.append("shared terms include " + ", ".join(terms[:4]))
        cites = [x["number"] for x, y in ((a, b), (b, a))
                 if re.search(rf"(?<![\w/])#{y['number']}\b", x.get("body") or "")]
        if cites:
            reasons.append("one description references the other")
        pairs.append({
            "a": a["number"], "b": b["number"], "score": round(float(score[i, j]), 3),
            "title_similarity": round(title_score, 3),
            "body_similarity": None if body_score is None else round(body_score, 3),
            "terms": terms, "reason": "Potential duplicate: " + "; ".join(reasons or ["overall word overlap"]) + ".",
            "scope": "-".join(sorted((a["state"], b["state"]), reverse=True)),
        })
    return pairs
