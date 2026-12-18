"""Clean and deduplicate collected data. Usage: python -m training.prepare_dataset"""
import json

import pandas as pd

import config
from backend.classification import prepare_records
from training.collect_data import read_jsonl, write_jsonl


def prepare():
    rows, quality = prepare_records(read_jsonl(config.RAW_PATH))
    write_jsonl(config.DATASET_PATH, [{k: v for k, v in r.items() if k != "text"} for r in rows])
    config.QUALITY_PATH.parent.mkdir(parents=True, exist_ok=True)
    config.QUALITY_PATH.write_text(json.dumps(quality, indent=2), encoding="utf-8")
    return rows, quality


if __name__ == "__main__":
    rows, quality = prepare()
    print(json.dumps(quality, indent=2))
    if rows:
        frame = pd.DataFrame(rows)
        print("\nExamples per repository and category:\n", pd.crosstab(frame["repo"], frame["category"]))
    if not quality["trainable"]:
        print("\nNot enough data to train reliably yet. Collect more.")
