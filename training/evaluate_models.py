"""Print the saved evaluation. Usage: python -m training.evaluate_models"""
import sys

import pandas as pd

import config


def show(evaluation):
    print(f"Selected: {evaluation['selected_model']}  (train {evaluation['train_size']}, test {evaluation['test_size']})")
    print("Split:", evaluation["split"])
    columns = ["cv_macro_f1", "accuracy", "macro_f1", "weighted_f1", "precision", "recall"]
    print(pd.DataFrame({n: {c: r[c] for c in columns} for n, r in evaluation["models"].items()}).T.round(3))
    best = evaluation["models"][evaluation["selected_model"]]
    print("\nPer class:\n", pd.DataFrame(best["per_class"]).T.round(3))
    print("\nConfusion matrix (rows = actual):")
    print(pd.DataFrame(best["confusion_matrix"], index=evaluation["classes"], columns=evaluation["classes"]))


if __name__ == "__main__":
    if not config.EVALUATION_PATH.exists():
        sys.exit("No evaluation yet. Run: python -m training.train_models")
    show(config.load_json(config.EVALUATION_PATH))
