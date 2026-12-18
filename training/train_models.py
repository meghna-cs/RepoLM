"""Train with repository-group validation.

Usage: python -m training.train_models [--quick] [--include-old-holdout]
"""
import argparse
import json
import shutil
import sys

import config
from backend.classification import InsufficientData, train
from training.collect_data import holdout_repositories, load_sources, read_jsonl


def backup_baseline(model_path, evaluation_path):
    """Keep the original model and results the first time the new pipeline runs. Never overwritten."""
    if not evaluation_path.exists() or "methodology_version" in config.load_json(evaluation_path):
        return
    for source in (evaluation_path, model_path):
        target = source.with_name(f"{source.stem}_baseline{source.suffix}")
        if source.exists() and not target.exists():
            shutil.copy2(source, target)


def run(raw_path=config.RAW_PATH, model_path=config.MODEL_PATH, evaluation_path=config.EVALUATION_PATH,
        grid="quick", include_old_holdout=False):
    backup_baseline(model_path, evaluation_path)
    settings = load_sources()
    excluded = list(settings.get("final_test_repositories", []))
    if not include_old_holdout:
        excluded += holdout_repositories(evaluation_path)
    bundle = train(read_jsonl(raw_path), model_path, excluded, grid)
    evaluation_path.parent.mkdir(parents=True, exist_ok=True)
    evaluation_path.write_text(json.dumps(bundle["evaluation"], indent=2), encoding="utf-8")
    from training.analyse_errors import write_report
    write_report(bundle["oof"], evaluation_path.parent / "errors_validation", bundle["pipeline"],
                 training=bundle["oof"])
    return bundle["evaluation"]


if __name__ == "__main__":
    from training.evaluate_models import show
    from training.prepare_dataset import prepare
    parser = argparse.ArgumentParser()
    parser.add_argument("--quick", action="store_true", help="small search grid (faster)")
    parser.add_argument("--include-old-holdout", action="store_true",
                        help="also train on the previous hold-out repositories (ends that comparison)")
    args = parser.parse_args()
    if not config.RAW_PATH.exists():
        sys.exit("No data yet. Run: python -m training.collect_data")
    prepare()
    try:
        show(run(grid="quick" if args.quick else "full", include_old_holdout=args.include_old_holdout))
    except InsufficientData as error:
        sys.exit(str(error))
