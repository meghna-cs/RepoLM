"""Collect labelled public issues. Usage: python -m training.collect_data [--per-category 60]

Progress is saved after every request, so if the GitHub rate limit is reached you can
run the same command again later and it continues where it stopped.
"""
import argparse
import json
import re

import config
from backend.github_service import GitHubClient, GitHubError, parse_repo_url
from backend.preprocessing import map_labels
from backend.storage import now


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_jsonl(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    temporary.replace(path)


def load_sources():
    return config.load_json(config.SOURCES_PATH)


def holdout_repositories(evaluation_path=config.EVALUATION_PATH):
    """The original hold-out repositories, read from the original results themselves."""
    backup = evaluation_path.with_name("evaluation_baseline.json")
    for path in (backup, evaluation_path):
        if path.exists():
            evaluation = config.load_json(path)
            if "methodology_version" not in evaluation:
                split = evaluation.get("split", "")
                found = re.search(r"unseen in training \(([^)]*)\)", split)
                return [r.strip() for r in found.group(1).split(",")] if found else []
    return []


def collect(client=None, repositories=None, per_category=None, log=print, raw_path=config.RAW_PATH,
            check_only=False, frozen=()):
    """Fetch labelled issues. frozen repositories keep their existing records untouched."""
    client = client or GitHubClient()
    settings = load_sources()
    repositories = repositories or settings["repositories"]
    quota = {} if per_category else settings.get("category_quota", {})
    per_category = per_category or settings.get("per_category", 60)
    records = {r["url"]: r for r in read_jsonl(raw_path)}
    done_path = raw_path.with_suffix(".progress.json")
    done = set(json.loads(done_path.read_text()) if done_path.exists() and records else [])
    stopped, frozen = None, {f.lower() for f in frozen}
    for entry in repositories:
        try:
            repo = "/".join(parse_repo_url(entry))
            if repo.lower() in frozen and any(r["repo"].lower() == repo.lower() for r in records.values()):
                log(f"{repo}: skipped (previous hold-out, kept unchanged for comparison)")
                continue
            overrides = settings.get("label_overrides", {}).get(repo, {})
            labels = client.get_labels(repo)
            # One query per mapped label, so rarer categories are sampled deliberately.
            wanted = {}
            for label in labels:
                category, status = map_labels([label], overrides)
                if status == "mapped" and "," not in label:
                    wanted.setdefault(category, []).append(label)
            log(f"{repo}: usable labels {wanted or 'none'}")
            if check_only:
                continue
            for category, names in wanted.items():
                target = quota.get(category, per_category)
                for label in names[:4]:
                    key = f"{repo}|{label}|{target}"
                    if key in done:
                        continue
                    issues, warning = client.fetch_issues(repo, target, "all", labels=label)
                    for issue in issues:
                        records[issue["html_url"]] = {
                            "url": issue["html_url"], "repo": repo, "title": issue["title"],
                            "body": issue["body"][:6000], "labels": issue["labels"],
                            "category": map_labels(issue["labels"], overrides)[0], "collected_at": now()}
                    write_jsonl(raw_path, records.values())
                    log(f"  {category} [{label}]: {len(issues)} issues" + (f" ({warning})" if warning else ""))
                    if warning and "Partial" in warning:
                        raise GitHubError(warning, 429, "rate_limit")
                    done.add(key)
                    done_path.write_text(json.dumps(sorted(done)))
        except GitHubError as error:
            log(f"  {entry}: {error}")
            if error.code in ("rate_limit", "network", "bad_token"):
                stopped = str(error)
                break
    if not check_only:
        write_jsonl(raw_path, records.values())
    return {"records": len(records), "stopped": stopped}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-category", type=int, help="issues per label per repository (ignores quotas)")
    parser.add_argument("--repo", action="append", help="override the repository list (repeatable)")
    parser.add_argument("--check-labels", action="store_true", help="only show which labels would be used")
    parser.add_argument("--final-test", action="store_true", help="collect the separate, never-trained-on test set")
    args = parser.parse_args()
    settings = load_sources()
    path = config.FINAL_TEST_PATH if args.final_test else config.RAW_PATH
    summary = collect(
        repositories=args.repo or (settings["final_test_repositories"] if args.final_test else None),
        per_category=args.per_category, raw_path=path, check_only=args.check_labels,
        frozen=holdout_repositories())
    if not args.check_labels:
        from backend.classification import prepare_records
        quality = prepare_records(read_jsonl(path))[1]
        print(f"\n{summary['records']} records saved to {path}\nDataset quality report:")
        print(json.dumps(quality, indent=2))
        report = config.QUALITY_PATH.with_name("final_test_quality.json") if args.final_test else config.QUALITY_PATH
        report.parent.mkdir(parents=True, exist_ok=True)
        report.write_text(json.dumps(quality, indent=2), encoding="utf-8")
    if summary["stopped"]:
        print("Stopped early:", summary["stopped"], "\nRun the command again later to continue.")
