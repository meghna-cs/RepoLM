"""Orchestrates syncing and analysis."""
import json
import threading

import config
from backend import analytics, classification, clustering, duplicate_detection, priority_engine, recommendations
from backend.github_service import GitHubError, parse_repo_url


class IssueService:
    def __init__(self, storage, github, model_path=config.MODEL_PATH):
        self.storage, self.github, self.model_path = storage, github, model_path
        self.lock = threading.RLock()
        self._cache = {}
        self.model = None
        self.reload_model()

    def reload_model(self):
        self.model = classification.load_model(self.model_path) if self.model_path.exists() else None
        self._cache.clear()

    def sync(self, url, limit=200, state="all", force=True, *, allow_cached_fallback=True):
        """Fetch from GitHub. On failure, fall back to the cached copy and say so."""
        owner, repo = parse_repo_url(url)
        name = f"{owner}/{repo}"
        cached = self.storage.get_repository(name)
        if cached and not force and cached["source"] == "live" and self._fresh(cached) \
                and cached.get("limit") == limit and cached.get("state_filter") == state:
            return cached, "Loaded from the local cache (synced under 15 minutes ago)."
        try:
            meta = self.github.get_repository(owner, repo)
            issues, warning = self.github.fetch_issues(meta["full_name"], limit, state)
        except GitHubError as error:
            if allow_cached_fallback and cached and error.code in ("network", "rate_limit", "github_error"):
                return cached, f"{error} Showing cached data from {cached['synced_at']}."
            raise
        meta.update(limit=limit, state_filter=state)
        self.storage.save_repository(meta, issues, "live", activate=False)
        return self.storage.get_repository(meta["full_name"]), warning

    @staticmethod
    def _fresh(repo):
        synced = analytics.parse_date(repo["synced_at"])
        return synced and (analytics.datetime.now(analytics.timezone.utc) - synced).total_seconds() < config.CACHE_TTL_SECONDS

    def load_synthetic(self):
        data = json.loads(config.DEMO_FIXTURE_PATH.read_text(encoding="utf-8"))
        cached = self.storage.get_repository(data["repository"]["full_name"])
        if cached and cached["source"] == "synthetic":
            return cached
        self.storage.save_repository(data["repository"], data["issues"], "synthetic", activate=False)
        return self.storage.get_repository(data["repository"]["full_name"])

    def analyse(self, threshold=None, k=None, *, repo=None):
        if repo is None:
            repo = self.storage.get_repository()
        if not repo:
            return None
        threshold = config.DUPLICATE_THRESHOLD if threshold is None else threshold
        key = (repo["full_name"], repo["synced_at"], repo["source"], threshold, k, self.storage.version,
               self.model and self.model["trained_at"])
        with self.lock:
            if key not in self._cache:
                if len(self._cache) > 8:
                    self._cache.clear()
                self._cache[key] = self._analyse(repo, threshold, k)
            return self._cache[key]

    def _analyse(self, repo, threshold, k):
        name = repo["full_name"]
        issues = self.storage.get_issues(name)
        reviews, overrides = self.storage.get_reviews(name), self.storage.get_overrides(name)
        pairs = duplicate_detection.find_duplicates(issues, threshold)
        similar = {}
        for p in pairs:
            p["status"] = reviews.get((p["a"], p["b"]), "unreviewed")
            if p["status"] != "rejected":
                for this, other in ((p["a"], p["b"]), (p["b"], p["a"])):
                    similar.setdefault(this, []).append(
                        {"other": other, "score": p["score"], "terms": p["terms"], "status": p["status"]})
        clusters = clustering.cluster_issues(issues, k)
        rows = []
        for issue, result in zip(issues, classification.classify(issues, self.model)):
            number = issue["number"]
            duplicates = similar.get(number, [])
            rows.append({
                **issue, "category": result["category"], "classification": result, "duplicates": duplicates,
                "priority": priority_engine.assess(issue, result["category"],
                                                   [d["other"] for d in duplicates], overrides.get(number)),
                "cluster": clusters["assignments"].get(number),
            })
        by_id = {c["id"]: c for c in clusters["clusters"]}
        for row in rows:
            row["recommendations"] = recommendations.for_issue(row, by_id.get(row["cluster"]))
        self.storage.save_analyses(name, rows)
        return {
            "repository": repo, "rows": rows, "pairs": pairs, "clusters": clusters, "threshold": threshold,
            "analytics": analytics.compute(rows, pairs, clusters["clusters"]),
            "recommendations": recommendations.for_repository(rows, clusters["clusters"], pairs),
        }
