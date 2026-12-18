# RepoLM

**Understand your repository. Decode your issues.**

RepoLM is a local GitHub repository intelligence app for maintainers. It turns issue titles, descriptions and metadata into suggested categories, potential duplicate groups, explainable priorities and repository-level insights.

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB)
![Flask 3.x](https://img.shields.io/badge/Flask-3.x-30363D)
![scikit-learn 1.9.1](https://img.shields.io/badge/scikit--learn-model%20built%20with%201.9.1-F7931E)
![Last verified test run: 78 passed](https://img.shields.io/badge/pytest-78%20passed-238636)

[Features](#key-features) · [Evaluation](#dataset-and-evaluation) · [Installation](#installation) · [Usage](#usage)

## Overview

RepoLM is for open-source maintainers, repository administrators and contributors who triage GitHub issues. It runs as a Flask application on your computer and reads public issues through the GitHub REST API. Duplicate reviews and priority overrides are stored in local SQLite.

## The problem

Large backlogs mix bugs, requests, questions and documentation work. Reports about the same failure can use different language, and urgent defects can be buried among newer issues. Manual sorting takes time away from investigating and fixing the underlying problems.

## The solution

Connect a public repository and choose which issues to fetch. RepoLM classifies the sample, compares reports, scores urgency and aggregates the results. Each view helps maintainers inspect the underlying evidence and decide what to do next.

## Key features

| Feature | What it does | Method |
| --- | --- | --- |
| ML issue classification | Suggests Bug Report, Documentation, Feature Request, Performance, Question / Support, or Security. Uncertain predictions can require review. | Supervised word and character TF-IDF with Logistic Regression for the saved model. GitHub labels or keyword rules are identified when used as fallbacks. |
| Duplicate detection | Shows candidate pairs, similarity percentages, shared terms and side-by-side issue descriptions. Review decisions are local. | Lexical word and character TF-IDF with cosine similarity. |
| Priority assessment | Shows severity signals such as crash wording, labels, similar issues and engagement. Maintainers can override the result locally. | Explainable rule-based scoring. |
| Issue clustering | Groups reports into recurring themes and shows representative issues and keywords. | Unsupervised TF-IDF and K-Means. |
| AI Triage | Classifies a draft report, shows supporting terms and review reasons, and compares it with the connected repository's history. | Saved classifier or labelled fallback, lexical similarity and priority rules. |
| Maintainer recommendations | Suggests next steps with evidence, including requesting details, reviewing pairs and escalating urgent issues. | Rules over issue signals and analysis results. |
| Repository insights | Shows category and priority distribution, issue trends, backlog age, common terms and resolution times where available. | Descriptive analytics over the fetched sample. |
| CSV and JSON export | Downloads analysed issues for further reporting. JSON also includes repository metadata and recommendations. | Local Flask export endpoints. |

## Screenshots

The workspace screenshots use the offline synthetic demo. The homepage preview also labels its illustrative records.

| Landing page | Overview |
| --- | --- |
| ![RepoLM landing page](static/assets/screenshot-landing.png) | ![RepoLM Overview dashboard](static/assets/screenshot-overview.png) |

![RepoLM duplicate comparison and review](static/assets/screenshot-duplicates.png)

## System architecture

```mermaid
flowchart LR
    UI["Browser: HTML, CSS, vanilla JS"] --> API["Flask API"]
    API --> SERVICE["IssueService"]
    SERVICE --> GH["GitHub REST API"]
    SERVICE <--> DB[("SQLite cache, reviews and settings")]
    SERVICE --> ML["Classification"]
    SERVICE --> DUP["TF-IDF duplicate detection"]
    SERVICE --> CLUSTER["K-Means clustering"]
    SERVICE --> PRIORITY["Priority rules"]
    DUP --> PRIORITY
    SERVICE --> INSIGHTS["Analytics and recommendations"]
    TRAIN["Collection, cleaning and grouped validation"] --> MODEL[("Saved classifier and evaluation reports")]
    MODEL --> ML
```

The browser uses same-origin JSON APIs. Flask validates repository URLs and coordinates retrieval, caching, classification, duplicate comparison, clustering, priority assessment and analytics. The offline demo bypasses GitHub and uses the bundled synthetic fixture. See [Architecture](ARCHITECTURE.md) and [API documentation](API_DOCUMENTATION.md).

## Machine learning methodology

1. Collect public labelled issues using the repositories configured in `data/training/sources.json`. Pull requests are excluded.
2. Clean titles and descriptions, map labels to the supported categories, and remove unusable, exact duplicate and near-duplicate examples. Configured rules resolve some label overlaps.
3. Build TF-IDF features from the issue text. Candidate vectorisers are fitted inside each training fold.
4. Compare Logistic Regression, Multinomial Naive Bayes and a dummy baseline using repository-grouped cross-validation. Select the model by pooled out-of-fold macro F1.
5. Fit the selected configuration on the development data and evaluate it separately on repositories excluded from training. The held-out evaluation also removes overlap with training examples.

Classification is supervised. Clustering is unsupervised. Duplicate comparison measures lexical similarity, and priority uses explicit rules. See the [model card](MODEL_CARD.md) and [data sources](DATA_SOURCES.md).

## Dataset and evaluation

The saved artefacts select **Logistic Regression with word and character TF-IDF**. The two evaluation stages answer different questions.

| Stage | Scope | Accuracy | Macro F1 | Weighted F1 |
| --- | --- | ---: | ---: | ---: |
| Repository-grouped cross-validation | 4,097 usable labelled issues from 10 repositories | 68.8% | 0.670 | 0.691 |
| Independent final test | 1,232 scored issues from three unseen repositories | 67.9% | 0.644 | 0.685 |

The final test uses `grafana/grafana`, `jupyterlab/jupyterlab` and `moby/moby`. **1,232** is the number of scored examples reported in the final evaluation.

| Independent test class | F1 |
| --- | ---: |
| Bug Report | 0.80 |
| Documentation | 0.58 |
| Feature Request | 0.61 |
| Performance | 0.68 |
| Question / Support | 0.43 |
| Security | 0.77 |

Sources in the workspace are `data/results/dataset_quality.json`, `data/results/evaluation.json` and `data/results/final_evaluation.json`. These are dataset-specific results. The classifier's scores are uncalibrated, and the weakest class on this test was Question / Support.

## Technology stack

| Layer | Technology |
| --- | --- |
| Runtime and HTTP | Python 3.11+, Flask 3.x, Requests 2.x |
| Browser | HTML, CSS, vanilla JavaScript and SVG |
| ML and data | scikit-learn, NumPy, pandas, Joblib |
| Storage | SQLite |
| Tests | pytest and an optional Chromium-family browser test |

The saved model was fitted with **scikit-learn 1.9.1**. Use that version when loading the existing model if your installed version differs.

## Project structure

```text
app.py                 Flask application and API routes
config.py              Environment and project paths
backend/               Retrieval, storage, analysis and inference
training/              Collection, preparation, training and evaluation
templates/             Application entry point and landing page
static/
  assets/              SVG brand marks and screenshots
  css/                 Shared theme and landing layout
  js/                  Hash routing, workspace and landing interactions
data/
  demo/                Synthetic issue fixture
  reference/           Historical reported baseline
  results/             Local evaluation outputs
  training/            Training source configuration and local datasets
instance/              Local SQLite database
models/                Locally saved model artefacts
tests/                 API, analysis and browser checks
```

The saved model, datasets, SQLite database and evaluation outputs are local artefacts. A source-only copy may contain only the versioned fixtures and configuration.

## Installation

Run these commands from the project root with Python 3.11 or later.

### Windows PowerShell

```powershell
py -3 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
python app.py
```

If activation is blocked, use `.\venv\Scripts\python.exe` in place of `python`. The included `run_windows.bat` also creates the environment, installs dependencies and opens the browser. If you already have a `.env`, keep it and use the example as a configuration reference.

### macOS and Linux

```sh
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) unless you set a different `PORT`.

## GitHub token setup

Public repositories work without a token, subject to GitHub's unauthenticated API limit. To increase the limit, set `GITHUB_TOKEN` in your local `.env` and restart the app. Use a least-privilege token for public repository reads. The placeholder below is intentionally empty.

```dotenv
GITHUB_TOKEN=
PORT=5000
```

RepoLM keeps the token server-side. Keep `.env` and local artefacts out of public commits.

## Usage

1. Start RepoLM and select **Open App** on the landing page.
2. In **Repository Search**, paste a public GitHub URL such as `https://github.com/streamlit/streamlit`, select an issue limit and state, then choose **Analyse**. Use the offline synthetic demo when you want to explore without contacting GitHub.
3. Review **Overview** and **Repository Insights**, then use **Issue Explorer**, **Duplicate Detection**, **Issue Clusters**, **Priority Analysis** and **AI Triage** to inspect the details.
4. Use **Export CSV** or **Export JSON** from Overview or Issue Explorer.
5. Select **Back to Repository Search** to leave the workspace and keep its local cache. **Model Lab** and **Data & Settings** are available even without a selected repository.

## Testing

```sh
python -m pytest
```

The last verified run passed all **78 tests**, including the browser test in headless Edge. The suite covers Flask endpoints, preprocessing, classification, duplicates, priorities and analytics. If Chromium, Chrome or Edge is installed, the browser test also checks the responsive landing page and workspace routes. The suite uses fixture or mocked GitHub data.

## Limitations

- Classification accuracy varies across repositories and categories. Maintainers should review predictions, especially low-confidence results.
- Lexical duplicate comparison can miss differently worded descriptions of the same problem.
- Priority is rule-based. Its evidence reflects the issue text, labels and other available signals.
- K-Means clusters can be noisy, especially in small or mixed issue samples.
- Analytics cover the newest issues fetched under the selected limit and state filter. Missing dates, sparse labels and API limits affect what can be measured.
- The app is designed for a single local workspace. A shared instance shares the active repository selection.

## Future improvements

Potential next steps include evaluating multilingual repositories, calibrating review scores on more unseen repositories, comparing duplicate detection with semantic retrieval, and making backlog views robust to missing timestamps.

## Contributing

Use a local fixture or the synthetic demo for reproducible changes. Include the failing workflow, expected behaviour and the pytest result when proposing changes. Keep credentials, cached repository data and local model artefacts out of contributions. If your change affects evaluation, document the split and compare it on the same held-out repositories.

## License

Licensing has not yet been specified in a repository license file.
