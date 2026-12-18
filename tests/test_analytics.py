from datetime import datetime, timezone

from backend.analytics import compute
from backend.clustering import cluster_issues


def test_clustering(fixture_issues):
    result = cluster_issues(fixture_issues, 4)
    assert result["available"] and len(result["assignments"]) == len(fixture_issues)
    assert all(c["open"] + c["closed"] == c["size"] for c in result["clusters"])
    assert not cluster_issues(fixture_issues[:5])["available"]


def test_analytics():
    rows = [{"number": n, "title": "export fails", "state": state, "category": "Bug Report", "assignees": [],
             "created_at": "2026-01-01T00:00:00Z", "closed_at": closed, "html_url": "",
             "priority": {"level": "High", "overridden": False}}
            for n, state, closed in ((1, "open", None), (2, "closed", "2026-01-11T00:00:00Z"))]
    data = compute(rows, [], [], now=datetime(2026, 2, 1, tzinfo=timezone.utc))
    assert data["totals"]["open"] == 1 and data["totals"]["high_priority"] == 1
    assert data["resolution_days"]["median"] == 10
    assert data["backlog_age"]["30–90 days"] == 1
    assert compute([], [], [])["resolution_days"] is None
