# RepoLM data sources

## Configured repositories (`data/training/sources.json`)
| Repository | URL | What was checked (December 2026) |
|---|---|---|
| streamlit/streamlit | https://github.com/streamlit/streamlit | Issue page shows `type:bug`, `type:enhancement` |
| scikit-learn/scikit-learn | https://github.com/scikit-learn/scikit-learn | Triage docs mention `Bug`, `Enhancement`, `Documentation` |
| pypa/pip | https://github.com/pypa/pip | Triage docs describe a `type` label family; exact names not checked |
| pandas-dev/pandas | https://github.com/pandas-dev/pandas | Not checked |
| microsoft/vscode | https://github.com/microsoft/vscode | Not checked |

The collector reads each repository's labels and logs which ones it can use. Model Lab and the
saved `data/results/dataset_quality.json` report show the resulting distribution.

## Added in version 2 (labels NOT checked; run `--check-labels`)
Training: apache/airflow, kubernetes/kubernetes, angular/angular, electron/electron, nodejs/node.
Final test only: grafana/grafana, moby/moby, jupyterlab/jupyterlab. All are under https://github.com/.
A repository without usable labels contributes nothing. Quotas: up to 200 per Security label and 120 per
Bug Report or Documentation label (4 labels per category at most), 60 otherwise.

Security labels such as `area/security` mark a topic, not a report type. Model Lab's quality report counts
examples where Security won over a Bug or Feature label (`resolved_by_precedence`); inspect them.

## Retrieval
GitHub REST API (https://docs.github.com/en/rest/issues/issues): `/repos/{repo}/labels`, then
`/repos/{repo}/issues?labels=...`, pull requests removed. Stored fields: URL, repository, title, body
(first 6,000 characters), labels, category, collection time. Author names are not stored in the dataset.
(The app's local cache does keep the author and assignee usernames for display.)

## Collection date
Each collected record has its own `collected_at`. The saved dataset used 4,097 labelled issues
from 10 repositories. A source-only copy may omit the locally collected issues.

## Demo data
`data/demo/synthetic_demo.json` is **synthetic**, written for this project. It is never used for training
and carries no GitHub links.

## Label mapping
`data/label_mapping.json`. Example: `type: bug` → Bug Report, `enhancement` → Feature Request.

## Licence and usage caveats
A repository's source-code licence does not automatically cover issue text written by its users.
Use collected data locally for research and education, do not redistribute it, do not use it to contact
people, and follow GitHub's Terms of Service and Acceptable Use Policies
(https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies).
This is not legal advice.
