"""RepoLM web server. Run: python app.py"""
import csv
import io
import json
import logging
import os
import re
import threading
import webbrowser
from urllib.parse import urlparse

from flask import Flask, Response, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

import config
from backend.classification import InsufficientData, classify
from backend.github_service import GitHubClient, GitHubError
from backend.issue_service import IssueService
from backend.priority_engine import LEVELS, assess
from backend.storage import Storage
from training.collect_data import collect, holdout_repositories, read_jsonl
from training.train_models import run as run_training

log = logging.getLogger("issuepilot")


class ApiError(Exception):
    def __init__(self, message, status=400, code="bad_request"):
        super().__init__(message)
        self.status, self.code = status, code


def create_app(db_path=config.DB_PATH, github=None, model_path=config.MODEL_PATH,
               raw_path=config.RAW_PATH, evaluation_path=config.EVALUATION_PATH):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
    app.json.sort_keys = False
    service = IssueService(Storage(db_path), github or GitHubClient(), model_path)
    app.service = service
    job = {"running": False, "log": [], "result": None}
    write_lock = threading.Lock()

    @app.before_request
    def guard():
        host = (urlparse("//" + request.host).hostname or "").lower()
        if host not in config.ALLOWED_HOSTS:
            raise ApiError("Host not allowed. See ALLOWED_HOSTS in .env.", 403, "forbidden_host")
        if request.method == "POST":
            origin = request.headers.get("Origin")
            if origin and urlparse(origin).netloc != request.host:
                raise ApiError("Cross-site requests are not allowed.", 403, "cross_origin")
            if not request.is_json:
                raise ApiError("Send a JSON body.", 415, "unsupported_media_type")

    @app.after_request
    def headers(response):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.errorhandler(Exception)
    def on_error(error):
        if isinstance(error, (ApiError, GitHubError)):
            return jsonify(error={"code": error.code, "message": str(error)}), error.status
        if isinstance(error, HTTPException):
            return jsonify(error={"code": error.name, "message": error.description}), error.code
        log.exception("Unhandled error on %s", request.path)
        return jsonify(error={"code": "internal", "message": "Something went wrong. See the terminal log."}), 500

    def body():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError("The body must be a JSON object.")
        return data

    def writable():
        if config.PUBLIC_DEMO:
            raise ApiError("This action is disabled on the public demo.", 403, "read_only")

    def number_arg(name, low, high, cast=float):
        value = request.args.get(name)
        if value in (None, ""):
            return None
        try:
            value = cast(value)
        except ValueError:
            raise ApiError(f"'{name}' must be a number.")
        if not low <= value <= high:
            raise ApiError(f"'{name}' must be between {low} and {high}.")
        return value

    def analysis():
        result = service.analyse(number_arg("threshold", 0.15, 0.95), number_arg("k", 2, 12, int))
        if result is None:
            raise ApiError("Connect a repository first.", 404, "no_repository")
        return result

    def public(row):
        keys = ("number", "title", "state", "category", "labels", "created_at", "closed_at", "html_url",
                "comments", "reactions", "cluster")
        info = row["classification"]
        return {**{k: row[k] for k in keys}, "priority": row["priority"]["level"],
                "priority_score": row["priority"]["score"], "score": info["score"], "method": info["method"],
                "low_confidence": info["low_confidence"],
                "review_required": info.get("review_required", info["low_confidence"]), "duplicate_count": len(row["duplicates"])}

    def summary(repo, notice=None):
        issues = service.storage.get_issues(repo["full_name"])
        return {"repository": repo, "count": len(issues), "notice": notice, "rate_limit": service.github.rate_limit}

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/health")
    def health():
        return jsonify(status="ok", model=bool(service.model), authenticated=bool(service.github.token),
                       public_demo=config.PUBLIC_DEMO, rate_limit=service.github.rate_limit,
                       demo_repository=config.DEMO_REPOSITORY, limits=config.ISSUE_LIMITS)

    def sync_from(data, url, *, allow_cached_fallback=True):
        limit, state = data.get("limit", 200), data.get("state", "all")
        if limit not in config.ISSUE_LIMITS:
            raise ApiError(f"limit must be one of {config.ISSUE_LIMITS}.")
        if state not in ("all", "open", "closed"):
            raise ApiError("state must be all, open or closed.")
        return service.sync(url, limit, state, force=bool(data.get("force")),
                            allow_cached_fallback=allow_cached_fallback)

    @app.post("/api/repository/connect")
    def connect():
        data = body()
        with write_lock:
            if data.get("synthetic"):
                repo, notice = service.load_synthetic(), "Synthetic demonstration data. These are not real GitHub issues."
            else:
                url = config.DEMO_REPOSITORY if data.get("demo") else data.get("url")
                repo, notice = sync_from(data, url, allow_cached_fallback=False)
            result = service.analyse(repo=repo)
            response = jsonify(repository=repo, count=len(result["rows"]), notice=notice,
                               rate_limit=service.github.rate_limit)
            service.storage.set_setting("active_repository", repo["full_name"])
            return response

    @app.post("/api/repository/sync")
    def sync():
        data = body()
        with write_lock:
            repo = service.storage.get_repository()
            if not repo:
                raise ApiError("Connect a repository first.", 404, "no_repository")
            if repo["source"] == "synthetic":
                return jsonify(summary(repo, "Synthetic data cannot be synced from GitHub."))
            data = {"limit": repo.get("limit", 200), "state": repo.get("state_filter", "all"), **data, "force": True}
            repo, notice = sync_from(data, repo["full_name"])
            service.storage.set_setting("active_repository", repo["full_name"])
            return jsonify(summary(repo, notice))

    @app.get("/api/repository/summary")
    def repository_summary():
        repo = service.storage.get_repository()
        return jsonify(summary(repo) if repo else {"repository": None, "rate_limit": service.github.rate_limit})

    @app.post("/api/repository/disconnect")
    def disconnect_repository():
        with write_lock:
            service.storage.set_setting("active_repository", None)
        return jsonify(ok=True)

    @app.get("/api/issues")
    def issues():
        result = analysis()
        args, rows = request.args, result["rows"]
        query = args.get("q", "").strip().lower()[:200]
        if query:
            rows = [r for r in rows if query in r["title"].lower() or query == f"#{r['number']}"
                    or query in (r.get("body") or "").lower()]
        for field in ("state", "category"):
            if args.get(field):
                rows = [r for r in rows if r[field] == args[field]]
        if args.get("priority"):
            rows = [r for r in rows if r["priority"]["level"] == args["priority"]]
        return jsonify(total=len(rows), issues=[public(r) for r in rows])

    def find(number):
        result = analysis()
        row = next((r for r in result["rows"] if r["number"] == number), None)
        if not row:
            raise ApiError("Issue not found in the synced data.", 404, "not_found")
        return result, row

    @app.get("/api/issues/<int:number>")
    def issue(number):
        result, row = find(number)
        lookup = {r["number"]: r for r in result["rows"]}
        duplicates = [{**d, "title": lookup[d["other"]]["title"], "state": lookup[d["other"]]["state"],
                       "url": lookup[d["other"]]["html_url"]} for d in row["duplicates"]]
        cluster = next((c for c in result["clusters"]["clusters"] if c["id"] == row["cluster"]), None)
        return jsonify({**row, "duplicates": duplicates, "cluster_info": cluster,
                        "source": result["repository"]["source"]})

    @app.post("/api/issues/<int:number>/override")
    def override(number):
        writable()
        priority = body().get("priority")
        if priority is not None and priority not in LEVELS:
            raise ApiError(f"priority must be one of {LEVELS} or null.")
        result, _ = find(number)
        service.storage.set_override(result["repository"]["full_name"], number, priority)
        return jsonify(ok=True)

    @app.post("/api/analyze")
    def analyze_text():
        data = body()
        title, text = data.get("title"), data.get("body", "")
        if not isinstance(title, str) or not title.strip() or not isinstance(text, str):
            raise ApiError("A title is required and the body must be text.")
        draft = {"number": 0, "title": title[:300], "body": text[:20000], "labels": [], "state": "open",
                 "html_url": "", "comments": 0, "reactions": 0}
        info = classify([draft], service.model)[0]
        similar = []
        repo = service.storage.get_repository()
        if repo:
            from backend.duplicate_detection import find_duplicates
            history = service.storage.get_issues(repo["full_name"])
            lookup = {i["number"]: i for i in history}
            for p in find_duplicates(history + [draft], 0.2, max_pairs=10 ** 6):
                if p["a"] == 0:
                    other = lookup[p["b"]]
                    similar.append({**p, "other": p["b"], "title": other["title"], "state": other["state"],
                                    "url": other["html_url"]})
        similar = similar[:5]
        priority = assess(draft, info["category"],
                          [s["other"] for s in similar if s["score"] >= config.DUPLICATE_THRESHOLD])
        return jsonify(classification=info, priority=priority, similar=similar,
                       history_size=len(service.storage.get_issues(repo["full_name"])) if repo else 0)

    @app.get("/api/duplicates")
    def duplicates():
        result = analysis()
        lookup = {r["number"]: r for r in result["rows"]}

        def brief(n):
            r = lookup[n]
            return {"number": n, "title": r["title"], "state": r["state"], "url": r["html_url"],
                    "body": (r.get("body") or "")[:1500]}

        return jsonify(threshold=result["threshold"], source=result["repository"]["source"],
                       pairs=[{**p, "first": brief(p["a"]), "second": brief(p["b"])} for p in result["pairs"]])

    @app.post("/api/duplicates/review")
    def review():
        writable()
        data = body()
        a, b, status = data.get("a"), data.get("b"), data.get("status")
        if not (isinstance(a, int) and isinstance(b, int) and a != b) \
                or status not in ("confirmed", "rejected", "review", "unreviewed"):
            raise ApiError("Provide two different issue numbers and a valid status.")
        repo = service.storage.get_repository()
        if not repo:
            raise ApiError("Connect a repository first.", 404, "no_repository")
        known = {i["number"] for i in service.storage.get_issues(repo["full_name"])}
        if a not in known or b not in known:
            raise ApiError("Unknown issue number.", 404, "not_found")
        service.storage.set_review(repo["full_name"], a, b, status)
        return jsonify(ok=True)

    @app.get("/api/clusters")
    def clusters():
        result = analysis()
        return jsonify({k: v for k, v in result["clusters"].items() if k != "assignments"})

    @app.get("/api/analytics")
    def analytics_view():
        from backend.analytics import compute
        result, args = analysis(), request.args
        rows = result["rows"]
        for key, getter in (("state", lambda r: r["state"]), ("category", lambda r: r["category"]),
                            ("priority", lambda r: r["priority"]["level"])):
            if args.get(key):
                rows = [r for r in rows if getter(r) == args[key]]
        for key in ("from", "to"):
            if args.get(key) and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args[key]):
                raise ApiError("Dates must be YYYY-MM-DD.")
        if args.get("from"):
            rows = [r for r in rows if (r.get("created_at") or "")[:10] >= args["from"]]
        if args.get("to"):
            rows = [r for r in rows if (r.get("created_at") or "")[:10] <= args["to"]]
        numbers = {r["number"] for r in rows}
        pairs = [p for p in result["pairs"] if p["a"] in numbers or p["b"] in numbers]
        clusters_here = [{**c, "size": len(numbers & set(c["numbers"]))} for c in result["clusters"]["clusters"]]
        data = compute(rows, pairs, [c for c in clusters_here if c["size"]])
        return jsonify({**data, "recommendations": result["recommendations"],
                        "all_categories": sorted({r["category"] for r in result["rows"]})})

    @app.get("/api/model/status")
    def model_status():
        records = read_jsonl(raw_path)
        quality = config.load_json(config.QUALITY_PATH) if config.QUALITY_PATH.exists() else None
        model = service.model
        stale = model_path.exists() and not model
        return jsonify(trained=bool(model), name=model and model["name"], trained_at=model and model["trained_at"],
                       records=len(records), quality=quality, sources=config.load_json(config.SOURCES_PATH),
                       job=job, stale_model=stale)

    def refresh_dataset():
        from training.prepare_dataset import prepare
        if raw_path == config.RAW_PATH and raw_path.exists():
            prepare()

    @app.post("/api/data/collect")
    def collect_data():
        writable()
        if job["running"]:
            raise ApiError("Collection is already running.", 409, "busy")
        job.update(running=True, log=[], result=None)

        def work():
            try:
                frozen = holdout_repositories(evaluation_path)
                job["result"] = collect(GitHubClient(), log=job["log"].append, raw_path=raw_path, frozen=frozen)
                refresh_dataset()
            except Exception:
                log.exception("Data collection failed")
                job["result"] = {"stopped": "Collection failed. See the terminal log."}
            finally:
                job["running"] = False

        threading.Thread(target=work, daemon=True).start()
        return jsonify(started=True), 202

    @app.post("/api/model/train")
    def train_model():
        writable()
        body()
        if job["running"]:
            raise ApiError("Wait for data collection to finish.", 409, "busy")
        with write_lock:
            try:
                refresh_dataset()
                evaluation = run_training(raw_path, model_path, evaluation_path)
            except InsufficientData as error:
                raise ApiError(str(error), 422, "insufficient_data")
            service.reload_model()
        return jsonify(evaluation)

    @app.get("/api/model/evaluation")
    def evaluation():
        if not (evaluation_path.exists() and model_path.exists()):
            raise ApiError("No model has been trained and evaluated yet.", 404, "no_evaluation")
        return jsonify(config.load_json(evaluation_path))

    @app.get("/api/model/report")
    def model_report():
        def optional(path):
            return config.load_json(path) if path.exists() else None

        folder = evaluation_path.parent
        current = optional(evaluation_path)
        improved = current if current and "methodology_version" in current else None
        original = optional(folder / "evaluation_baseline.json") or (current if current and not improved else None)
        return jsonify(
            original=original, reported=optional(config.REPORTED_BASELINE_PATH), improved=improved,
            final=optional(folder / "final_evaluation.json"),
            errors={name: optional(folder / f"errors_{name}" / "summary.json")
                    for name in ("validation", "original")})

    def export_rows():
        result = analysis()
        out = []
        for r in result["rows"]:
            out.append({
                "number": r["number"], "title": r["title"], "state": r["state"], "url": r["html_url"],
                "category": r["category"], "category_method": r["classification"]["method"],
                "model_score": r["classification"]["score"], "priority": r["priority"]["level"],
                "priority_score": r["priority"]["score"],
                "potential_duplicates": " ".join(f"#{d['other']}" for d in r["duplicates"]),
                "recommendations": " | ".join(x["action"] for x in r["recommendations"]),
                "data_source": result["repository"]["source"]})
        return result, out

    def download(content, mimetype, name):
        return Response(content, mimetype=mimetype,
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/api/export/csv")
    def export_csv():
        _, rows = export_rows()
        safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v
        buffer = io.StringIO()
        if rows:
            writer = csv.DictWriter(buffer, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows({k: safe(v) for k, v in r.items()} for r in rows)
        return download("\ufeff" + buffer.getvalue(), "text/csv", "repolm.csv")

    @app.get("/api/export/json")
    def export_json():
        result, rows = export_rows()
        recs = [x for r in result["rows"] for x in r["recommendations"]]
        return download(json.dumps({"repository": result["repository"], "issues": rows,
                                    "recommendations": recs}, indent=2), "application/json", "repolm.json")

    @app.post("/api/cache/clear")
    def clear():
        writable()
        data = body()
        if job["running"]:
            raise ApiError("Wait for data collection to finish.", 409, "busy")
        with write_lock:
            service.storage.clear()
            service._cache.clear()
        if data.get("training"):
            import shutil
            folder = evaluation_path.parent
            for path in (raw_path, raw_path.with_suffix(".progress.json"), model_path, evaluation_path,
                         model_path.with_name(f"{model_path.stem}_baseline{model_path.suffix}"),
                         folder / "evaluation_baseline.json", folder / "final_evaluation.json"):
                path.unlink(missing_ok=True)
            for name in ("validation", "original"):
                shutil.rmtree(folder / f"errors_{name}", ignore_errors=True)
            if raw_path == config.RAW_PATH:
                config.DATASET_PATH.unlink(missing_ok=True)
                config.QUALITY_PATH.unlink(missing_ok=True)
            service.reload_model()
        return jsonify(ok=True)

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
    application = create_app()
    address = f"http://127.0.0.1:{config.PORT}"
    print(f"\n  RepoLM — Understand your repository. Decode your issues.\n  Open {address}   (Ctrl+C to stop)\n")
    if os.environ.get("OPEN_BROWSER") == "1":
        threading.Timer(1.2, webbrowser.open, [address]).start()
    application.run(host="127.0.0.1", port=config.PORT, debug=False, threaded=True)
