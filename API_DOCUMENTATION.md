# RepoLM API

Base: `http://127.0.0.1:5000`. POST bodies are JSON. Errors: `{"error":{"code","message"}}`.
Read endpoints accept `threshold` (0.15–0.95) and `k` (2–12).

| Method and path | Input | Returns |
|---|---|---|
| GET `/api/health` | | model, token presence, rate limit, limits |
| POST `/api/repository/connect` | `{url, limit: 100/200/300/500, state: all/open/closed, force}` or `{demo:true}` or `{synthetic:true}` | repository, count, notice |
| POST `/api/repository/sync` | `{}` (reuses last settings) | same as connect |
| GET `/api/repository/summary` | | connected repository |
| POST `/api/repository/disconnect` | `{}` | clears the active selection and keeps cached repository data and reviews |
| GET `/api/issues` | `q, state, category, priority` | `total, issues[]` |
| GET `/api/issues/<number>` | | full issue, classification, priority, duplicates, cluster, recommendations |
| POST `/api/issues/<number>/override` | `{priority: Critical/High/Medium/Low/null}` | ok |
| POST `/api/analyze` | `{title, body}` | classification, priority, similar |
| GET `/api/duplicates` | | pairs with both issues |
| POST `/api/duplicates/review` | `{a, b, status: confirmed/rejected/review/unreviewed}` | ok |
| GET `/api/clusters` | | clusters, silhouette |
| GET `/api/analytics` | `from, to, category, priority, state` | metrics and recommendations |
| GET `/api/model/status` | | training state, data quality, collection job |
| POST `/api/data/collect` | `{}` | 202, runs in background |
| POST `/api/model/train` | `{}` | evaluation (422 if too little data) |
| GET `/api/model/evaluation` | | evaluation (404 if none) |
| GET `/api/model/report` | | original, reported, improved, final results and error summaries |
| GET `/api/export/csv`, `/api/export/json` | | download |
| POST `/api/cache/clear` | `{training: bool}` | ok |

Statuses: 400 invalid input, 401 bad token, 403 host/origin/read-only, 404 not found, 409 busy,
415 not JSON, 422 insufficient data, 429 rate limit, 502/503 GitHub or network.
