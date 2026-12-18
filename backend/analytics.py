"""Repository analytics computed only from the fetched issues."""
from collections import Counter
from datetime import datetime, timedelta, timezone
from statistics import mean, median

from sklearn.feature_extraction.text import CountVectorizer

from backend.clustering import STOP
from backend.preprocessing import clean_title


def parse_date(value):
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _months(rows, key):
    return Counter(r[key][:7] for r in rows if r.get(key))


def compute(rows, pairs, clusters, now=None):
    now = now or datetime.now(timezone.utc)
    open_rows = [r for r in rows if r["state"] == "open"]
    closed = [r for r in rows if r["state"] == "closed"]
    durations = [(parse_date(r["closed_at"]) - parse_date(r["created_at"])).total_seconds() / 86400
                 for r in closed if parse_date(r.get("closed_at")) and parse_date(r.get("created_at"))]
    created, closed_by = _months(rows, "created_at"), _months(rows, "closed_at")
    months = sorted(set(created) | set(closed_by))[-18:]
    ages = {"< 7 days": 0, "7–30 days": 0, "30–90 days": 0, "90–365 days": 0, "> 1 year": 0}
    old = []
    for r in open_rows:
        start = parse_date(r.get("created_at"))
        if not start:
            continue
        days = (now - start).days
        key = list(ages)[0 if days < 7 else 1 if days < 30 else 2 if days < 90 else 3 if days < 365 else 4]
        ages[key] += 1
        old.append((days, r))
    terms = []
    if rows:
        try:
            vectorizer = CountVectorizer(stop_words=STOP, binary=True, min_df=2,
                                         token_pattern=r"(?u)\b[A-Za-z_][A-Za-z_]{2,}\b")
            totals = vectorizer.fit_transform([clean_title(r["title"]) for r in rows]).sum(axis=0).A1
            names = vectorizer.get_feature_names_out()
            terms = [{"term": str(names[i]), "count": int(totals[i])} for i in totals.argsort()[::-1][:12]]
        except ValueError:
            pass
    recent_start, previous_start = now - timedelta(days=90), now - timedelta(days=180)
    dates = [d for d in (parse_date(r.get("created_at")) for r in rows) if d]
    rising = []
    covered = bool(dates) and min(dates) <= previous_start
    if covered:
        window = lambda a, b: Counter(r["category"] for r in rows
                                      if (d := parse_date(r.get("created_at"))) and a <= d < b)
        recent, previous = window(recent_start, now + timedelta(days=1)), window(previous_start, recent_start)
        rising = [{"category": c, "recent": n, "previous": previous[c]} for c, n in recent.most_common()
                  if n > previous[c]]
    duplicate_status = Counter(p["status"] for p in pairs)
    return {
        "totals": {
            "analysed": len(rows), "open": len(open_rows), "closed": len(closed),
            "high_priority": sum(r["priority"]["level"] in ("Critical", "High") for r in open_rows),
            "potential_duplicates": sum(p["status"] != "rejected" for p in pairs),
            "awaiting_review": sum(not r["priority"]["overridden"] and not r["assignees"] for r in open_rows),
        },
        "categories": dict(Counter(r["category"] for r in rows).most_common()),
        "priorities": {l: sum(r["priority"]["level"] == l for r in rows) for l in ("Critical", "High", "Medium", "Low")},
        "states": {"open": len(open_rows), "closed": len(closed)},
        "timeline": [{"month": m, "created": created[m], "closed": closed_by[m]} for m in months],
        "duplicates": {s: duplicate_status[s] for s in ("unreviewed", "review", "confirmed", "rejected")},
        "clusters": [{"name": c["name"], "size": c["size"]} for c in clusters],
        "resolution_days": {"mean": round(mean(durations), 1), "median": round(median(durations), 1),
                            "sample": len(durations)} if durations else None,
        "backlog_age": ages,
        "oldest_open": [{"number": r["number"], "title": r["title"], "days": d, "url": r["html_url"]}
                        for d, r in sorted(old, key=lambda x: -x[0])[:6]],
        "open_by_category": dict(Counter(r["category"] for r in open_rows).most_common()),
        "common_terms": terms,
        "rising": rising, "rising_available": covered,
    }
