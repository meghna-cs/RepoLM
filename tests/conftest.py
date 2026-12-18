"""All tests run offline. Generated text here only checks that code works, never model quality."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeResponse:
    def __init__(self, data=None, status=200, headers=None, next_url=None, text=""):
        self._data, self.status_code, self.headers, self.text = data, status, headers or {}, text
        self.links = {"next": {"url": next_url}} if next_url else {}

    def json(self):
        return self._data


class FakeSession:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def raw_issue(number, **extra):
    return {"id": number, "number": number, "title": f"Issue {number}", "body": None, "state": "open",
            "labels": [{"name": "bug"}], "created_at": "2026-01-01T00:00:00Z", "user": {"login": "someone"}, **extra}


def training_records(per_class=40):
    words = {"bug": ["crash", "traceback", "exception", "broken", "fails", "error"],
             "enhancement": ["add", "support", "option", "allow", "proposal", "feature"],
             "documentation": ["docs", "typo", "readme", "example", "explain", "guide"]}
    areas = ["login", "upload", "export", "dashboard", "install", "database", "webhook", "cache"]
    records = []
    for label, vocabulary in words.items():
        for i in range(per_class):
            a, b, c = (vocabulary[(i + k) % 6] for k in range(3))
            area, other = areas[i % 8], areas[(i // 8 + i + 3) % 8]
            records.append({
                "url": f"https://github.com/test/{label}{i}", "repo": f"test/repo{i % 2}", "labels": [label],
                "title": f"{a} {area} {b} case {label[:3]}{i} {other}",
                "body": f"{c} {a} when {area} meets {other}, ref{i * 7919} item{i * 104729} {label}{i}"})
    return records


@pytest.fixture
def fixture_issues():
    path = Path(__file__).resolve().parents[1] / "data" / "demo" / "synthetic_demo.json"
    return json.loads(path.read_text(encoding="utf-8"))["issues"]


@pytest.fixture
def client(tmp_path):
    from app import create_app
    from backend.github_service import GitHubClient
    app = create_app(db_path=tmp_path / "t.db", github=GitHubClient(token="", session=FakeSession(), sleep=lambda s: None),
                     model_path=tmp_path / "m.joblib", raw_path=tmp_path / "raw.jsonl",
                     evaluation_path=tmp_path / "eval.json")
    return app.test_client()
