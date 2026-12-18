# RepoLM 8-minute demo

## Do this the day before
1. Optionally add a `GITHUB_TOKEN` to `.env` to raise the API request limit.
2. Confirm the saved model and reports are present in Model Lab. The recorded independent test
   scored 0.644 macro F1 and 67.9% accuracy on 1,232 issues from unseen repositories.
3. Start on the landing page, select **Open App** and choose **Live demo repository**.
   Use the labelled offline synthetic demo if the network is unavailable.
4. On Duplicate Detection, find one real pair you agree is similar. Write down the numbers: #____ and #____
   (If none appears, lower the threshold or try 300–500 issues.)
5. Pick one urgent issue and one interesting cluster.

| Time | Screen | Say and do |
|---|---|---|
| 0–1 | Landing | **Problem:** triage is repetitive and slow. **Solution:** evidence-backed triage that stays read-only. |
| 1–2 | Overview | Load `streamlit/streamlit`. Point out source, sync time, rate limit, pull requests excluded. |
| 2–3 | Explorer, issue drawer | Category, model score (uncalibrated), supporting terms. Mention if the issue was in training. |
| 3–4 | Duplicates | Show your pair, shared terms, side by side. Confirm it. Say it is lexical similarity. |
| 4–5 | Priority | Each point is visible. Override one. |
| 5–6 | Clusters | Show a recurring theme; change k. |
| 6–7 | Insights, Overview | Backlog age, resolution time, recommendations, export. |
| 7–8 | Model Lab | Baseline vs models, split method, confusion matrix, weakest class. Impact and limitations. |

**Innovation:** not just a classifier. Classification, duplicates, priority and themes feed one
recommendation list, and every item shows its source and evidence.

**Architecture:** one Flask app, SQLite, scikit-learn; no paid services.

**Dataset:** 4,097 usable labelled issues across 10 training repositories. The grouped validation
macro F1 was 0.670 and the independent test macro F1 was 0.644.

**Impact:** meant to reduce repetitive sorting. We have not measured time saved, so do not quote a figure.

## Likely questions
- **Why not an LLM?** Zero cost, runs offline after sync, reproducible, and the terms behind a prediction are visible.
- **How accurate is it?** Quote the fresh-test macro F1 from unseen repositories, not the validation score. Name the weakest class.
- **Why macro F1?** Classes are imbalanced; it weighs each class equally.
- **How did you avoid leakage?** Near-duplicates removed before splitting, vectoriser inside the pipeline,
  template headings and title prefixes stripped, repositories held out when coverage allows.
- **Is priority machine learning?** No. There is no reliable ground truth, so it is a documented heuristic.
- **Would it catch paraphrased duplicates?** Often not. Sentence embeddings would be the next step.
- **Can it change my repository?** No. It only sends GET requests.
