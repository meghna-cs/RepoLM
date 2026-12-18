from backend.priority_engine import assess


def issue(title, body="", labels=()):
    return {"title": title, "body": body, "labels": list(labels)}


def test_crash_with_evidence():
    result = assess(issue("App crashes on upload", "Steps to reproduce: upload"), "Bug Report", [97])
    assert result["level"] == "High" and result["method"] == "heuristic"
    assert {"crash", "reproducible", "per_similar_report"} <= {f["signal"] for f in result["factors"]}


def test_single_keyword_is_never_critical():
    assert assess(issue("Possible vulnerability?"), None)["level"] in ("Low", "Medium")


def test_explicit_label_and_override():
    assert assess(issue("x", labels=["priority: critical"]))["level"] == "Critical"
    overridden = assess(issue("x", labels=["P0"]), override="Low")
    assert overridden["level"] == "Low" and overridden["suggested"] == "Critical"


def test_negation_and_documentation():
    assert not any(f["signal"] == "crash" for f in assess(issue("It does not crash"))["factors"])
    assert assess(issue("Typo"), "Documentation")["level"] == "Low"
