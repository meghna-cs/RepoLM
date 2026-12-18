import csv
import io

from backend.storage import Storage
from tests.conftest import FakeResponse, raw_issue, training_records


def load(client):
    assert client.post("/api/repository/connect", json={"synthetic": True}).status_code == 200


def test_no_repository_is_a_clear_error(client):
    response = client.get("/api/issues")
    assert response.status_code == 404 and response.json["error"]["code"] == "no_repository"


def test_validation_and_security(client):
    assert client.post("/api/repository/connect", json={"url": "https://evil.com/a/b"}).status_code == 400
    assert client.post("/api/repository/connect", json={"url": "a/b", "limit": 999999}).status_code == 400
    assert client.post("/api/repository/connect", data="x").status_code == 415
    assert client.post("/api/cache/clear", json={}, headers={"Origin": "https://evil.com"}).status_code == 403
    assert client.get("/api/health", headers={"Host": "evil.com"}).status_code == 403
    load(client)
    assert client.get("/api/duplicates?threshold=abc").status_code == 400
    assert client.get("/api/issues/99999").status_code == 404


def test_every_read_endpoint(client):
    load(client)
    for url in ("/", "/api/health", "/api/repository/summary", "/api/issues?q=crash&state=open", "/api/issues/1",
                "/api/duplicates", "/api/clusters?k=4", "/api/analytics?from=2026-01-01&state=open",
                "/api/model/status", "/api/export/json"):
        assert client.get(url).status_code == 200, url
    assert client.get("/api/model/evaluation").status_code == 404


def test_reviews_overrides_and_clear(client):
    load(client)
    assert client.post("/api/duplicates/review", json={"a": 2, "b": 1, "status": "rejected"}).status_code == 200
    pair = next(p for p in client.get("/api/duplicates").json["pairs"] if (p["a"], p["b"]) == (1, 2))
    assert pair["status"] == "rejected"
    client.post("/api/issues/1/override", json={"priority": "Low"})
    assert client.get("/api/issues/1").json["priority"]["level"] == "Low"
    client.post("/api/cache/clear", json={})
    assert client.get("/api/repository/summary").json["repository"] is None


def test_csv_export_and_formula_protection(client):
    load(client)
    storage = client.application.service.storage
    issues = storage.get_issues("synthetic/demo-app")
    issues[0]["title"] = "=HYPERLINK(1)"
    storage.save_repository({"full_name": "synthetic/demo-app"}, issues, "synthetic", "2030-01-01T00:00:00+00:00")
    text = client.get("/api/export/csv").get_data(as_text=True).lstrip("\ufeff")
    rows = list(csv.DictReader(io.StringIO(text)))
    assert len(rows) == len(issues) and any(r["title"] == "'=HYPERLINK(1)" for r in rows)


def test_storage_persists(tmp_path):
    Storage(tmp_path / "a.db").save_repository({"full_name": "o/r"}, [{"number": 1}], "live")
    again = Storage(tmp_path / "a.db")
    assert again.get_repository()["full_name"] == "o/r" and again.get_issues("o/r") == [{"number": 1}]


def test_live_sync_then_cached_fallback(client):
    session = client.application.service.github.session
    session.responses = [FakeResponse({"full_name": "o/r"}), FakeResponse([raw_issue(1)])]
    assert client.post("/api/repository/connect", json={"url": "o/r"}).json["count"] == 1
    session.responses = [FakeResponse(status=429)]
    data = client.post("/api/repository/sync", json={}).json
    assert data["count"] == 1 and "cached" in data["notice"]


def test_disconnect_preserves_repository_and_global_data(client, tmp_path):
    load(client)
    service = client.application.service
    storage = service.storage
    repo = storage.get_repository()
    issues = storage.get_issues(repo["full_name"])
    storage.set_review(repo["full_name"], 1, 2, "rejected")
    storage.set_setting("example_global_setting", True)
    analysis = service.analyse()
    files = [tmp_path / name for name in ("m.joblib", "raw.jsonl", "eval.json")]
    for path in files:
        path.write_bytes(b"existing artifact")

    assert client.post("/api/repository/disconnect", json={}).status_code == 200
    assert client.get("/api/repository/summary").json["repository"] is None
    assert client.get("/api/issues").status_code == 404
    assert storage.get_repository(repo["full_name"]) == repo
    assert storage.get_issues(repo["full_name"]) == issues
    assert storage.get_reviews(repo["full_name"]) == {(1, 2): "rejected"}
    assert storage.get_setting("example_global_setting") is True
    assert all(path.read_bytes() == b"existing artifact" for path in files)
    load(client)
    assert service.analyse() is analysis


def test_activate_only_after_analysis_and_restore_empty_repository(client, monkeypatch):
    service = client.application.service
    session = service.github.session

    def broken_analysis(*args, **kwargs):
        assert service.storage.get_repository() is None
        raise RuntimeError("analysis failed")

    session.responses = [FakeResponse({"full_name": "o/empty"}), FakeResponse([])]
    with monkeypatch.context() as patch:
        patch.setattr(service, "_analyse", broken_analysis)
        assert client.post("/api/repository/connect", json={"url": "o/empty"}).status_code == 500
    assert client.get("/api/repository/summary").json["repository"] is None
    assert client.post("/api/repository/connect", json={"url": "o/empty"}).json["count"] == 0
    with client.application.test_client() as refreshed:
        assert refreshed.get("/api/repository/summary").json["repository"]["full_name"] == "o/empty"
        assert refreshed.get("/api/analytics").json["totals"]["analysed"] == 0
    assert len(session.calls) == 2

    session.responses = [FakeResponse(status=404)]
    assert client.post("/api/repository/connect", json={"url": "o/missing"}).status_code == 404
    assert client.get("/api/repository/summary").json["repository"]["full_name"] == "o/empty"


def test_failed_switch_keeps_previously_cached_repositories(client):
    service = client.application.service
    session = service.github.session
    session.responses = [FakeResponse({"full_name": "o/first"}), FakeResponse([raw_issue(1)])]
    assert client.post("/api/repository/connect", json={"url": "o/first"}).status_code == 200
    client.post("/api/repository/disconnect", json={})
    session.responses = [FakeResponse(status=429)]
    assert client.post("/api/repository/connect", json={"url": "o/first", "force": True}).status_code == 429
    assert client.get("/api/repository/summary").json["repository"] is None
    assert len(service.storage.get_issues("o/first")) == 1
    session.responses = [FakeResponse({"full_name": "o/second"}), FakeResponse([raw_issue(2)])]
    assert client.post("/api/repository/connect", json={"url": "o/second"}).status_code == 200
    assert client.get("/api/issues").json["issues"][0]["number"] == 2
    assert service.storage.get_issues("o/first")[0]["number"] == 1


def test_analyse_draft_and_train(client, tmp_path):
    load(client)
    draft = client.post("/api/analyze", json={"title": "Crash while uploading a large CSV file"}).json
    assert draft["classification"]["method"] == "heuristic" and draft["similar"]
    assert client.post("/api/model/train", json={}).status_code == 422
    import json
    (tmp_path / "raw.jsonl").write_text("".join(json.dumps(r) + "\n" for r in training_records()), encoding="utf-8")
    assert client.post("/api/model/train", json={}).status_code == 200
    assert client.get("/api/model/evaluation").status_code == 200
    assert client.get("/api/issues").json["issues"][0]["method"] == "ml_model"
    client.post("/api/cache/clear", json={"training": True})
    assert client.get("/api/health").json["model"] is False
