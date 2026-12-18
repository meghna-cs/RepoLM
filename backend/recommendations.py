"""Evidence-based suggestions. Nothing is ever written back to GitHub."""
import re

from backend.preprocessing import map_labels


def _item(action, reason, evidence, next_step, issue=None):
    return {"action": action, "reason": reason, "evidence": evidence, "next_step": next_step,
            "number": issue["number"] if issue else None, "title": issue["title"] if issue else None,
            "url": issue["html_url"] if issue else None}


def for_issue(row, cluster=None):
    if row["state"] != "open":
        return []
    out, body = [], row.get("body") or ""
    category, priority = row["category"], row["priority"]
    if priority["level"] in ("Critical", "High"):
        out.append(_item("Review this high-priority issue", f"Urgency is assessed as {priority['level']}.",
                         [f["reason"] for f in priority["factors"] if f["points"] > 0],
                         "Verify the impact, then assign an owner or adjust the priority.", row))
    if row["duplicates"]:
        best = row["duplicates"][0]
        out.append(_item("Investigate a potential duplicate", f"Lexically similar to #{best['other']}.",
                         [f"Similarity {best['score']:.0%}", "Shared terms: " + (", ".join(best["terms"][:5]) or "none")],
                         f"Compare both issues. If they match, link #{best['other']} and decide which to keep.", row))
    if category == "Bug Report":
        if not re.search(r"(steps to reproduce|to reproduce|reproduc|```|minimal example)", body, re.I):
            out.append(_item("Request reproduction steps", "No reproduction steps or code block were detected.",
                             [f"Description length: {len(body)} characters"],
                             "Ask: “Could you share the exact steps or a minimal example that triggers this?”", row))
        if not re.search(r"(\bversion\b|\bwindows\b|\blinux\b|\bmac ?os\b|\bpython\s?\d|\bbrowser\b|environment)",
                         body, re.I):
            out.append(_item("Request environment information", "No version or platform details were detected.",
                             ["No mention of version, OS, Python or browser"],
                             "Ask: “Which version, operating system and runtime are you using?”", row))
    elif len(body.strip()) < 40:
        out.append(_item("Request clarification", "The description is empty or very short.",
                         [f"Description length: {len(body.strip())} characters"],
                         "Ask the author to describe the goal and the current behaviour.", row))
    if category == "Question / Support":
        out.append(_item("Consider a documentation improvement", "A user question can indicate a documentation gap.",
                         [f"Categorised as {category}"],
                         "Answer it, then check whether the docs should cover this.", row))
    info = row["classification"]
    if info["method"] != "github_label" and map_labels(row["labels"])[1] == "unmapped" and category != "Unclassified":
        source = "ML model" if info["method"] == "ml_model" else "keyword rule (heuristic)"
        if not info["low_confidence"]:
            out.append(_item(f"Consider applying a “{category}” label", f"Suggested by the {source}.",
                             ["Matched terms: " + ", ".join(info["terms"][:5]),
                              "Existing labels: " + (", ".join(row["labels"]) or "none")],
                             "Confirm the category, then label the issue on GitHub.", row))
    if cluster and cluster["open"] >= 5:
        out.append(_item("Check a recurring theme", f"Part of the “{cluster['name']}” group.",
                         [f"{cluster['open']} open and {cluster['closed']} closed issues in this statistical group"],
                         "Review the group for a shared topic before handling this in isolation.", row))
    return out


def for_repository(rows, clusters, pairs):
    out = []
    urgent = [r for r in rows if r["state"] == "open" and r["priority"]["level"] in ("Critical", "High")]
    if urgent:
        out.append(_item(f"Triage {len(urgent)} high-priority open issue(s)",
                         "These carry the strongest urgency signals.",
                         [f"#{r['number']} {r['title']}" for r in urgent[:4]],
                         "Open Priority Analysis and work from the top."))
    open_pairs = [p for p in pairs if p["scope"] != "closed-closed" and p["status"] == "unreviewed"]
    if open_pairs:
        out.append(_item(f"Review {len(open_pairs)} potential duplicate pair(s)",
                         "Resolving duplicates shrinks the backlog.",
                         [f"#{p['a']} and #{p['b']} ({p['score']:.0%})" for p in open_pairs[:4]],
                         "Open Duplicate Detection and confirm or reject each pair."))
    for cluster in sorted(clusters, key=lambda c: c["open"], reverse=True)[:2]:
        if cluster["open"] >= 5:
            out.append(_item(f"Look into the recurring theme “{cluster['name']}”",
                             f"{cluster['open']} open issues share vocabulary.",
                             ["Keywords: " + ", ".join(cluster["keywords"][:5])] +
                             [f"#{r['number']} {r['title']}" for r in cluster["representatives"][:2]],
                             "Check whether a tracking issue or docs page would help."))
    return out
