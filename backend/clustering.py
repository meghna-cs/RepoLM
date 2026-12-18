"""K-Means grouping of issue text into recurring themes."""
import numpy as np
from sklearn.cluster import KMeans
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics import silhouette_score

import config
from backend.preprocessing import clean_body, clean_title, remove_boilerplate

STOP = list(ENGLISH_STOP_WORDS | {
    "issue", "bug", "feature", "request", "expected", "behavior", "behaviour", "version", "steps", "reproduce",
    "use", "using", "used", "add", "like", "just", "need", "want", "does", "doesn", "don", "work", "works",
    "file", "code", "example", "description", "problem", "new", "set", "user", "users", "app", "error", "actual"})


def cluster_issues(issues, k=None):
    n = len(issues)
    if n < config.MIN_CLUSTER_ISSUES:
        return {"available": False, "clusters": [], "assignments": {},
                "message": f"Clustering needs at least {config.MIN_CLUSTER_ISSUES} issues (there are {n})."}
    bodies = remove_boilerplate([clean_body(i.get("body"), 1500) for i in issues])
    texts = [f"{clean_title(i['title'])} {clean_title(i['title'])} {b}" for i, b in zip(issues, bodies)]
    try:
        vectorizer = TfidfVectorizer(stop_words=STOP, max_df=0.5, min_df=2, max_features=5000, sublinear_tf=True,
                                     token_pattern=r"(?u)\b[A-Za-z_][A-Za-z_]{2,}\b")
        matrix = vectorizer.fit_transform(texts)
    except ValueError:
        return {"available": False, "clusters": [], "assignments": {},
                "message": "The issue text has too little shared vocabulary to cluster."}
    maximum = min(12, n // 4)

    def run(size):
        model = KMeans(n_clusters=size, n_init=5, random_state=42).fit(matrix)
        used = len(set(model.labels_))
        score = float(silhouette_score(matrix, model.labels_)) if 1 < used < n else None
        return model, score

    if k:
        k = max(2, min(int(k), maximum))
        model, silhouette = run(k)
    else:
        trials = [run(s) for s in range(min(4, maximum), min(10, maximum) + 1)]
        model, silhouette = max(trials, key=lambda t: t[1] if t[1] is not None else -1)
        k = model.n_clusters
    names = vectorizer.get_feature_names_out()
    clusters = []
    for index in range(k):
        members = np.where(model.labels_ == index)[0]
        if not len(members):
            continue
        terms = [str(names[t]) for t in np.argsort(model.cluster_centers_[index])[::-1][:6]
                 if model.cluster_centers_[index][t] > 0]
        distance = model.transform(matrix[members])[:, index]
        representative = [issues[members[m]] for m in np.argsort(distance)[:4]]
        clusters.append({
            "id": index, "name": " / ".join(terms[:3]).title() or "Miscellaneous", "size": len(members),
            "keywords": terms,
            "open": sum(issues[m]["state"] == "open" for m in members),
            "closed": sum(issues[m]["state"] == "closed" for m in members),
            "representatives": [{"number": i["number"], "title": i["title"], "url": i["html_url"],
                                 "state": i["state"]} for i in representative],
            "numbers": [issues[m]["number"] for m in members],
        })
    clusters.sort(key=lambda c: c["size"], reverse=True)
    for position, cluster in enumerate(clusters):
        cluster["id"] = position
    return {"available": True, "k": k, "max_k": maximum, "silhouette": silhouette, "clusters": clusters,
            "assignments": {num: c["id"] for c in clusters for num in c["numbers"]},
            "message": "Clusters are statistical groupings by shared words, not verified categories."}
