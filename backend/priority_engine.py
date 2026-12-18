"""Explainable, rule-based urgency scoring. This is a heuristic, not a trained model."""
import re

from backend.preprocessing import normalise_label
from config import DATA_DIR, load_json

SETTINGS = load_json(DATA_DIR / "priority_config.json")
LEVELS = ["Critical", "High", "Medium", "Low"]

_LABEL_LEVELS = [
    ("label_critical", r"^(priority[:/ -]?)?(critical|blocker|urgent|p0)$|^priority[:/ -]p0$|^severity[:/ -](critical|1|s1)$"),
    ("label_high", r"^priority[:/ -]?(high|p1)$|^(p1|high priority)$|^severity[:/ -](high|major|2|s2)$"),
    ("label_medium", r"^priority[:/ -]?(medium|p2)$|^(p2|medium priority)$|^severity[:/ -](medium|3|s3)$"),
    ("label_low", r"^priority[:/ -]?(low|p3|p4)$|^(p3|p4|low priority)$|^severity[:/ -](low|minor|4|s4)$"),
]
_NEGATION = re.compile(r"\b(no|not|never|without|doesn'?t|don'?t|isn'?t)\b[^.\n]{0,15}$", re.I)


def _mentions(pattern, text):
    for match in re.finditer(pattern, text, re.I):
        if not _NEGATION.search(text[max(0, match.start() - 30):match.start()]):
            return match.group(0)
    return None


def assess(issue, category=None, similar=(), override=None, settings=SETTINGS):
    weights, factors = settings["weights"], []
    text = f"{issue.get('title', '')}\n{issue.get('body') or ''}"[:8000]
    labels = [normalise_label(l) for l in issue.get("labels", [])]

    def add(key, reason, evidence="", points=None):
        factors.append({"signal": key, "points": weights[key] if points is None else points,
                        "reason": reason, "evidence": evidence})

    for key, pattern in _LABEL_LEVELS:
        hit = next((l for l in labels if re.search(pattern, l)), None)
        if hit:
            add(key, "A maintainer-applied priority or severity label is present.", f"label: {hit}")
            break
    security_label = next((l for l in labels if l.split(":")[-1].split("/")[-1] in ("security", "vulnerability")), None)
    if security_label:
        add("security_label", "Labelled as security related.", f"label: {security_label}")
    else:
        word = _mentions(r"\b(vulnerabilit\w+|CVE-\d{4}-\d+|XSS|SQL injection|remote code execution)\b", text)
        if word:
            add("security_wording", "Security wording found. This needs human verification.", word)
    loss = _mentions(r"\b(data loss|data corruption|corrupt(s|ed|ing)? (the )?(data|file|database)|"
                     r"(deletes?|deleted|loses?|lost|overwrites?) (all |my |the )?(data|files?|records?))\b", text)
    if loss:
        add("data_loss", "Reports possible data loss or corruption.", loss)
    crash = _mentions(r"\b(crash(es|ed|ing)?|segfault|segmentation fault|fatal error|unhandled exception|"
                      r"app(lication)? (freezes|hangs))\b", text)
    if crash:
        add("crash", "Reports an application crash or hang.", crash)
    regression = _mentions(r"\b(regression|used to work|stopped working|broke after)\b", text)
    if regression:
        add("regression", "Describes a regression.", regression)
    if category == "Bug Report":
        add("category_bug", "Categorised as a bug.")
    elif category == "Performance":
        add("category_performance", "Categorised as a performance problem.")
    elif category in ("Documentation", "Question / Support"):
        add("category_docs_or_question", f"Categorised as {category}.")
    repro = _mentions(r"(steps to reproduce|reproducible|reproduction|to reproduce|minimal example)", text)
    if repro and category not in ("Feature Request", "Documentation"):
        add("reproducible", "Includes reproduction information.", repro)
    if similar:
        add("per_similar_report", f"{len(similar)} similar report(s) found.",
            ", ".join(f"#{n}" for n in list(similar)[:5]),
            min(len(similar) * weights["per_similar_report"], weights["similar_reports_max"]))
    engagement = issue.get("reactions", 0) + issue.get("comments", 0)
    if engagement >= 20:
        add("engagement_high", "High community engagement.", f"{engagement} reactions and comments")
    elif engagement >= 5:
        add("engagement_some", "Some community engagement.", f"{engagement} reactions and comments")

    score = max(0, min(100, sum(f["points"] for f in factors)))
    level = next((l for l in LEVELS[:3] if score >= settings["thresholds"][l]), "Low")
    note = None
    if level == "Critical":
        explicit = any(f["signal"] == "label_critical" for f in factors)
        severe = sum(f["signal"] in ("data_loss", "crash", "security_label") for f in factors)
        if not explicit and severe < 2:
            level, note = "High", "Capped at High: Critical needs a critical label or two independent severe signals."
    return {"level": override or level, "suggested": level, "score": score, "overridden": bool(override),
            "factors": factors, "note": note, "method": "heuristic"}
