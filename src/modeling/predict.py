"""Score flows with a saved model. No training, no tuning: each model keeps the alarm cutoff from its own run (D-09).

    python -m src.modeling.predict data/processed/iot23/features_34-1.parquet --experiment V1+V3 --round 0 --seed 0
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from src import config as C


def load_model(experiment: str, k: int, seed: int) -> tuple[lgb.Booster, dict]:
    """The saved model of one run and its run record (features, cutoffs, metrics)."""
    run_id = f"{experiment}__r{k}__s{seed}"
    rec = json.loads((C.RESULTS / "runs" / f"{run_id}.json").read_text())
    model = lgb.Booster(model_file=C.MODELS / f"{run_id}.txt")
    if model.feature_name() != rec["features"]:
        raise RuntimeError(f"{run_id}: model and run file list different features")
    return model, rec


def predict(feats: pl.DataFrame, experiment: str, k: int, seed: int,
            fpr: float = C.MAIN_FPR) -> tuple[np.ndarray, np.ndarray]:
    """(risk score, alarm yes/no) per flow. An alarm is a score above the run's frozen cutoff."""
    model, rec = load_model(experiment, k, seed)
    scores = model.predict(feats.select(rec["features"]).to_numpy().astype(np.float32, copy=False))
    return scores, scores > rec[f"cutoff@{fpr:g}"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("features", type=Path, help="feature table made by features/build.py")
    ap.add_argument("--experiment", default="V1+V3")
    ap.add_argument("--round", type=int, default=0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, help="write score and alarm per flow to this parquet file")
    a = ap.parse_args()
    feats = pl.read_parquet(a.features)
    scores, alarm = predict(feats, a.experiment, a.round, a.seed)
    print(f"{a.experiment} round {a.round} seed {a.seed}: {int(alarm.sum()):,} of {len(alarm):,} flows raise an alarm "
          f"({alarm.mean():.2%})")
    if a.out:
        feats.select("capture", "c2_group", "block", "y").with_columns(score=pl.Series(scores), alarm=pl.Series(alarm)).write_parquet(a.out)


if __name__ == "__main__":
    main()
