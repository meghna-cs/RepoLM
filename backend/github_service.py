"""Read-only GitHub REST client. Only https://api.github.com is ever contacted."""
import re
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlparse

import requests

import config

_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class GitHubError(Exception):
    def __init__(self, message, status=502, code="github_error"):
        super().__init__(message)
        self.status, self.code = status, code


def parse_repo_url(value):
    """Accept 'https://github.com/owner/repo' or 'owner/repo'. Returns (owner, repo)."""
    if not isinstance(value, str) or not value.strip() or len(value) > 300:
        raise GitHubError("Enter a repository URL such as https://github.com/owner/repository", 400, "invalid_url")
    text = value.strip()
    if "://" in text or text.lower().startswith(("github.com/", "www.github.com/")):
        parsed = urlparse(text if "://" in text else "https://" + text)
        if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in ("github.com", "www.github.com"):
            raise GitHubError("Only github.com repository URLs are supported.", 400, "invalid_url")
        text = parsed.path
    parts = [p for p in text.strip("/").split("/") if p]
    if len(parts) >= 3 and parts[2] in ("issues", "pulls", "tree", "blob", "labels"):
        parts = parts[:2]
    if len(parts) != 2:
        raise GitHubError("The URL must point to a repository: owner/repository", 400, "invalid_url")
    owner, repo = parts[0], re.sub(r"\.git$", "", parts[1])
    if not _OWNER.match(owner) or not _REPO.match(repo) or repo in (".", ".."):
        raise GitHubError("That owner or repository name is not valid.", 400, "invalid_url")
    return owner, repo


def parse_issue(raw, repo):
    reactions = raw.get("reactions") or {}
    return {
        "id": raw.get("id"),
        "number": int(raw["number"]),
        "repo": repo,
        "title": raw.get("title") or "(no title)",
        "body": (raw.get("body") or "")[:20000],
        "state": raw.get("state") or "open",
        "labels": [l.get("name", "") if isinstance(l, dict) else str(l) for l in raw.get("labels") or []],
        "created_at": raw.get("created_at"),
        "updated_at": raw.get("updated_at"),
        "closed_at": raw.get("closed_at"),
        "author": (raw.get("user") or {}).get("login"),
        "assignees": [a.get("login") for a in raw.get("assignees") or []],
        "comments": raw.get("comments") or 0,
        "reactions": reactions.get("total_count", 0),
        "milestone": (raw.get("milestone") or {}).get("title"),
        "html_url": f"https://github.com/{repo}/issues/{int(raw['number'])}",
    }


class GitHubClient:
    def __init__(self, token=None, session=None, sleep=time.sleep, timeout=20, retries=3):
        self.session = session or requests.Session()
        self.token = config.GITHUB_TOKEN if token is None else token
        self.sleep, self.timeout, self.retries = sleep, timeout, retries
        self.rate_limit = {}

    def _headers(self):
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "RepoLM",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _record_rate(self, response):
        h = response.headers
        if "X-RateLimit-Remaining" in h:
            reset = h.get("X-RateLimit-Reset")
            self.rate_limit = {
                "limit": int(h.get("X-RateLimit-Limit", 0)),
                "remaining": int(h["X-RateLimit-Remaining"]),
                "reset": datetime.fromtimestamp(int(reset), timezone.utc).isoformat() if reset else None,
                "authenticated": bool(self.token),
            }

    def get(self, url, params=None):
        if url.startswith("/"):
            url = config.GITHUB_API + url
        redirects = attempt = 0
        while True:
            parsed = urlparse(url)
            if parsed.scheme != "https" or parsed.netloc != "api.github.com":
                raise GitHubError("Refused to contact a non-GitHub address.", 502, "unsafe_url")
            try:
                response = self.session.get(url, params=params, headers=self._headers(),
                                            timeout=self.timeout, allow_redirects=False)
            except (requests.Timeout, requests.ConnectionError):
                if attempt >= self.retries - 1:
                    raise GitHubError("Could not reach GitHub. Check your internet connection.", 503, "network")
                self.sleep(2 ** attempt)
                attempt += 1
                continue
            except requests.RequestException:
                raise GitHubError("The request to GitHub failed.", 502, "network")
            self._record_rate(response)
            code = response.status_code
            if code == 200:
                return response
            if code in (301, 302, 307) and redirects < 3:
                url, params, redirects = response.headers.get("Location", ""), None, redirects + 1
                continue
            if code >= 500 and attempt < self.retries - 1:
                self.sleep(2 ** attempt)
                attempt += 1
                continue
            if code == 429 or (code == 403 and (response.headers.get("X-RateLimit-Remaining") == "0"
                                               or "rate limit" in response.text.lower())):
                reset = self.rate_limit.get("reset")
                raise GitHubError("GitHub API rate limit reached." + (f" It resets at {reset} (UTC)." if reset else "")
                                  + " Add a GITHUB_TOKEN in .env for a higher limit.", 429, "rate_limit")
            if code == 401:
                raise GitHubError("GitHub rejected the token. Check GITHUB_TOKEN in .env.", 401, "bad_token")
            if code in (404, 451):
                raise GitHubError("Repository not found. It may be private, renamed or removed.", 404, "not_found")
            if code == 410:
                raise GitHubError("Issues are disabled for this repository.", 410, "issues_disabled")
            raise GitHubError(f"GitHub returned an unexpected response (HTTP {code}).", 502)

    def get_repository(self, owner, repo):
        data = self.get(f"/repos/{quote(owner)}/{quote(repo)}").json()
        return {"full_name": data["full_name"], "url": f"https://github.com/{data['full_name']}",
                "description": data.get("description") or "", "stars": data.get("stargazers_count")}

    def get_labels(self, repo, max_pages=8):
        labels, url, params = [], f"/repos/{repo}/labels", {"per_page": 100}
        for _ in range(max_pages):
            response = self.get(url, params)
            labels += [l["name"] for l in response.json()]
            url, params = response.links.get("next", {}).get("url"), None
            if not url:
                break
        return labels

    def fetch_issues(self, repo, limit=200, state="all", labels=None):
        """Newest issues first, pull requests excluded. Returns (issues, warning or None)."""
        issues, seen, warning = [], set(), None
        url = f"/repos/{repo}/issues"
        params = {"state": state, "per_page": 100, "sort": "created", "direction": "desc"}
        if labels:
            params["labels"] = labels
        # Pull requests share this endpoint, so more pages than limit/100 may be needed.
        max_pages = min(30, max(3, (limit // 100 + 1) * 5))
        for page in range(max_pages):
            try:
                response = self.get(url, params)
            except GitHubError as error:
                if issues:
                    warning = f"Partial result after {page} pages: {error}"
                    break
                raise
            for raw in response.json():
                if "pull_request" in raw or raw["number"] in seen:
                    continue
                seen.add(raw["number"])
                issues.append(parse_issue(raw, repo))
            url, params = response.links.get("next", {}).get("url"), None
            if len(issues) >= limit or not url:
                break
        else:
            warning = f"Stopped after {max_pages} pages; most entries were pull requests."
        return issues[:limit], warning
