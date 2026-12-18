# RepoLM changelog

## RepoLM branding and interface

- Added the RepoLM logo, favicon, landing page and shared dark workspace theme.
- Updated the README and model card with verified results from the saved evaluation.
- Kept the existing model, artefact paths, SQLite database and API routes.

## Version 2: methodology, error analysis and data collection

## Upgrade an existing installation (keeps your data, model and .env)
1. Copy your whole project folder somewhere safe as a backup.
2. Stop the app. Extract the new ZIP **over** the existing folder and choose *Replace*.
   The ZIP contains no dataset, model, database or `.env`. It does replace
   `data/label_mapping.json` and `data/training/sources.json`, so re-apply any edits of yours.
3. In the project folder, with the virtual environment active (`venv\Scripts\activate`):

       pip install -r requirements.txt
       python -m training.analyse_errors --source original   # 1. inspect the ORIGINAL model first
       python -m training.collect_data --check-labels        # 2. see which labels each repository offers
       python -m training.collect_data                       # 3. rerun if the rate limit stops it
       python -m training.train_models                       # 4. group-aware search (full grid)
       python -m training.collect_data --final-test          # 5. fresh repositories
       python -m training.final_evaluation                   # 6. once, after you stop changing things

Use the same virtual environment as before: a model saved by a different scikit-learn version cannot be loaded.

The first training run copies your old `evaluation.json` and `classifier.joblib` to
`*_baseline.*`. Those copies are never overwritten by later runs.

## What changed
| Area | Before | Now |
|---|---|---|
| Model selection | Stratified folds: a repository could be in training and validation | Folds hold out whole repositories |
| Previous hold-out | - | Read from your old results; excluded from training and further collection |
| Search | One setting per model | Word 1-1 and 1-2, character 3-5, word+character; C, alpha, min_df, class weighting |
| Uncertainty | Low-confidence flag | "Review required" with reasons, including possible security topics |
| Error analysis | None | CSV files and Model Lab views |
| Collector | 5 repositories, 60 per label | 10 training repositories, per-category quotas, label check, separate final test set |
| Labels | - | More aliases, `:emoji:` codes ignored, per-repository `label_overrides` |
| Model Lab | Current scores | Repository distribution, folds, per-class F1, errors, original vs improved |

New endpoint: `GET /api/model/report`. Existing endpoints and pages are unchanged apart from added fields.

## What your reported numbers show
Derived from the figures you sent, not from your records:

- Hold-out 519 issues, training 1,024.
- Security: 91 of 123 examples (74%) were in the hold-out, leaving 32 for training. About 14 of 91 were found.
- Question / Support: 211 training examples but only 32 in the hold-out. About 28 were found, among
  roughly 125 predictions of that class, so about 100 false positives.
- The 0.668 cross-validation score came from folds that shared repositories, so it is not comparable
  with the 0.514 hold-out score.

The small Security training set and the shift in class mix are likely contributors. The actual causes
(label quality, repository style, confused categories) need your records: see
`data/results/errors_original/`.

## Methodology
- **Selection:** pooled out-of-fold macro F1, leave-one-repository-out (or 5 group folds above 6 repositories).
  Vectorisers are fitted inside each training fold. Picking the best of many settings on the same folds
  makes the validation score optimistic.
- **Review threshold:** chosen on the same validation predictions (target 75% accuracy among accepted), also optimistic.
- **Final claim:** only `final_evaluation` on repositories never used before. Both models score the same issues,
  exact and near duplicates of training data are removed, and repeat runs are counted and flagged.
- **Previous hold-out:** also reported for both models, but once you have read its errors it is a reference only.
- `--include-old-holdout` adds those repositories to training. That gains data and ends that comparison.

## Not done
No oversampling or synthetic text was used for training. See the model card for the saved scores.
