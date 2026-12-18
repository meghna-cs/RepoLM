# RepoLM model card

## Purpose
Suggest a category (Bug Report, Feature Request, Documentation, Question / Support, Security,
Performance) for a GitHub issue, to assist a maintainer. Categories are trained only if at least
15 usable examples exist; at least 60 examples and 2 categories are required overall.

## Data
Public labelled issues collected by `training/collect_data.py` (see `DATA_SOURCES.md`).
Labels are mapped by exact match. The configured precedence rules resolve some label overlaps.
Unresolved conflicts, unmapped issues and duplicates are excluded. The saved model used 4,097
usable labelled issues across 10 repositories.

## Features
Title (repeated twice) plus cleaned body. TF-IDF candidates: word unigrams, word 1-2 grams, character 3-5 grams,
and words plus characters; min_df 2 or 5. Markdown headings, checklists and title prefixes such as "BUG:" are removed.

## Training and selection
Dummy, Multinomial Naive Bayes (alpha, uniform or fitted priors) and Logistic Regression (C; no, square-root
balanced or balanced class weights). Chosen by pooled macro F1 with whole repositories held out. Vectorisers
are fitted on training folds only.

## Evaluation
The saved Logistic Regression model uses word and character TF-IDF. It scored **0.670 macro F1**
in five-fold repository-grouped cross-validation, which was used for model selection.
The independent evaluation removed training overlap and scored **1,232** issues from
`grafana/grafana`, `jupyterlab/jupyterlab` and `moby/moby`.

| Independent test metric | Score |
|---|---:|
| Accuracy | 67.9% |
| Macro F1 | 0.644 |
| Weighted F1 | 0.685 |
| Bug Report F1 | 0.80 |
| Documentation F1 | 0.58 |
| Feature Request F1 | 0.61 |
| Performance F1 | 0.68 |
| Question / Support F1 | 0.43 |
| Security F1 | 0.77 |

The saved reports are `data/results/evaluation.json` and `data/results/final_evaluation.json`.

Recorded baseline (reported by the project owner, original method): Logistic Regression, hold-out of
microsoft/vscode and streamlit/streamlit, accuracy 0.545, macro F1 0.514, weighted F1 0.546,
Security recall 0.15, Question / Support precision 0.22.

The recorded baseline used a different test set. The current independent report contains the
selected model's results, so those older figures are historical context.

## Scores
Model scores are uncalibrated. A review-required state is shown, with reasons, for scores below the validation-chosen threshold, near ties, very few known words, or possible security wording.

## Limitations and bias
- Labels reflect each project's habits and are sometimes wrong.
- Mostly English, mostly Python-ecosystem sources; other communities may perform worse.
- Sampling per label changes class balance compared with real issue streams.
- Some template wording may still leak the label.
- Issues used in training are flagged in the UI; their predictions are not independent evidence.

## Appropriate use
Suggestions for human review. Not for automatic closing, labelling or security decisions.
