# RepoLM architecture

One Flask process serves the API and a single-page frontend. The public landing page and
repository search have separate routes. Repository workspace routes require an active selection;
Model Lab and Data & Settings are global routes.

```mermaid
flowchart LR
  UI[Browser: HTML CSS JS] -->|same-origin JSON| API[Flask app.py]
  API --> S[IssueService]
  S --> GH[GitHubClient] -->|HTTPS GET only| G[(api.github.com)]
  S --> DB[(SQLite)]
  S --> C[Classification] --> M[(models/classifier.joblib)]
  S --> D[Duplicates]
  S --> P[Priority rules]
  S --> K[K-Means clusters]
  D --> P
  S --> R[Recommendations]
  S --> A[Analytics]
  T[training/ scripts] --> GH
  T --> M
```

## Components
| File | Responsibility |
|---|---|
| `backend/github_service.py` | URL validation, pagination, pull-request exclusion, retries, rate limits |
| `backend/preprocessing.py` | Markdown/HTML/code cleanup, label mapping, template removal |
| `backend/classification.py` | Data checks, training, evaluation, prediction, fallback |
| `backend/duplicate_detection.py` | Title word+character and body word TF-IDF cosine similarity |
| `backend/priority_engine.py` | Weighted signals from `data/priority_config.json` |
| `backend/clustering.py` | TF-IDF + K-Means, silhouette-based default k |
| `backend/recommendations.py`, `analytics.py` | Evidence-based suggestions and metrics |
| `backend/storage.py` | SQLite tables, created at startup |
| `backend/issue_service.py` | Orchestration and in-memory analysis cache |

`issue_service.py` computes one analysis per (repository, sync time, threshold, k, local edits, model),
so pages share consistent results.

## Data flow
Connect → validate URL → fetch → store → classify → find pairs → score priority (uses pairs) →
cluster → recommend → aggregate → activate repository → JSON → UI (GitHub text is HTML-escaped).
Leaving the workspace clears only the active selection. Cached issues, overrides and review
decisions stay available when the repository is selected again.

## ML pipeline
collect → map labels → remove exact and near duplicates → drop held-out repositories →
repository-group cross-validation over a settings grid (`backend/experiments.py`) → fit the best on all
development data → `final_evaluation` on never-seen repositories. Vectorisers are fitted on training folds only.
`training/analyse_errors.py` exports error files.

## GitHub integration
Only `api.github.com` is contacted, including pagination and redirect targets. 20 s timeout,
exponential backoff for network errors and 5xx. A connection can reuse matching data synced in the
last 15 minutes. An explicit sync refreshes the data and can fall back to a cached copy after a
transient GitHub failure.

## Storage
`repositories`, `issues`, `reviews`, `overrides`, `analyses`, `settings`. Tokens are never stored.
Issue bodies are stored locally but not logged.

## Security
Host allow-list, Origin and JSON content-type checks on POST, 64 KB request limit, Content-Security-Policy,
CSV formula escaping, no execution of issue content. Load only model files you trained yourself,
because joblib files can run code.
