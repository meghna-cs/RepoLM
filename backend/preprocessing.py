"""Text cleaning and GitHub label normalisation."""
import html
import re

from config import DATA_DIR, load_json

LABEL_CONFIG = load_json(DATA_DIR / "label_mapping.json")
CATEGORIES = list(LABEL_CONFIG["categories"]) + ["Other"]

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]+")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_FENCE = re.compile(r"(```|~~~)(.*?)(\1|$)", re.S)
_HTML = re.compile(r"</?[a-zA-Z][^>\n]{0,200}>")
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
_URL = re.compile(r"https?://\S+")
_CHECKBOX = re.compile(r"^\s*[-*]\s*\[[ xX]\].*$", re.M)
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s.*$", re.M)
_TECH = re.compile(r"\b(?:[A-Z][A-Za-z]*(?:Error|Exception|Warning)|E\d{3,}|HTTP\s?[45]\d\d|segfault|SIGSEGV)\b")
# Title prefixes such as "BUG:" or "[Feature]" state the answer, so they are removed
# to stop the classifier learning the label from the template instead of the content.
_TITLE_TAG = re.compile(
    r"^\s*(?:\[[^\]]{1,30}\]|\(?(?:bug|bug report|feature|feature request|enh|enhancement|doc|docs|"
    r"documentation|question|qst|support|perf|performance|security|rfc)\)?\s*:)\s*", re.I)


def normalise_label(label):
    text = _EMOJI.sub("", str(label)).lower().strip()
    text = re.sub(r"(?:(?<=\s)|^):[a-z0-9_+-]+:(?=\s|$)", "", text)  # ":beetle:" style codes
    text = re.sub(r"\s+", " ", text)
    return re.sub(r"\s*([:/])\s*", r"\1", text).strip(" :")


_ALIASES = {normalise_label(a): cat for cat, aliases in LABEL_CONFIG["categories"].items() for a in aliases}


def map_labels(labels, overrides=None):
    """Return (category or None, status) where status is 'mapped', 'conflict' or 'unmapped'."""
    aliases = {**_ALIASES, **{normalise_label(k): v for k, v in (overrides or {}).items()}}
    found = {aliases[n] for n in map(normalise_label, labels or []) if aliases.get(n)}
    if not found:
        return None, "unmapped"
    if len(found) == 1:
        return found.pop(), "mapped"
    specific = [c for c in LABEL_CONFIG["precedence"] if c in found]
    if len(specific) == 1 and found - set(specific) <= {"Bug Report", "Feature Request"}:
        return specific[0], "mapped"
    return None, "conflict"


def strip_title_tags(title):
    previous = None
    title = title or ""
    while title != previous:
        previous, title = title, _TITLE_TAG.sub("", title)
    return title.strip()


def clean_body(body, max_chars=4000):
    """Remove markup and template noise but keep exception names and error codes."""
    text = html.unescape(str(body or "")[:20000])
    text = _COMMENT.sub(" ", text)
    technical = []

    def drop_code(match):
        technical.extend(_TECH.findall(match.group(2)))
        return " "

    text = _FENCE.sub(drop_code, text)
    text = _IMAGE.sub(" ", text)
    text = _LINK.sub(r"\1", text)
    text = _URL.sub(" ", text)
    text = _HTML.sub(" ", text)
    text = _CHECKBOX.sub(" ", text)
    text = _HEADING.sub(" ", text)
    text = _EMOJI.sub(" ", text)
    seen, lines = set(), []
    for line in text.splitlines():
        line = re.sub(r"[*_`>|#]+", " ", line)
        line = re.sub(r"\s+", " ", line).strip()
        if line and line.lower() not in seen and line.lower() not in ("_no response_", "no response"):
            seen.add(line.lower())
            lines.append(line)
    cleaned = "\n".join(lines)[:max_chars]
    if technical:
        cleaned += "\n" + " ".join(dict.fromkeys(technical))
    return cleaned.strip()


def clean_title(title):
    text = _EMOJI.sub(" ", strip_title_tags(html.unescape(str(title or ""))))
    return re.sub(r"\s+", " ", text.replace("`", " ")).strip()


def combine_text(title, body):
    """Title is repeated so that it carries more weight than the body."""
    t = clean_title(title)
    return f"{t}\n{t}\n{clean_body(body)}".strip()


def remove_boilerplate(bodies, min_count=5, fraction=0.15):
    """Drop lines shared by many issues (issue-template text)."""
    counts = {}
    for body in bodies:
        for line in set(body.lower().splitlines()):
            counts[line] = counts.get(line, 0) + 1
    limit = max(min_count, int(len(bodies) * fraction))
    return ["\n".join(l for l in b.splitlines() if counts.get(l.lower(), 0) < limit) for b in bodies]
