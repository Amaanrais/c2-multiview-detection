"""Train, save and test every experiment over 5 rounds x 5 seeds (D-09, D-10, D-12, D-06).

Round k: test = fold k; validation = benign blocks of fold (k+1) mod 5, used only to choose cutoffs;
training = everything else (botnet of the validation fold included, D-10).

Each run writes one JSON of metrics to RESULTS/runs/, the botnet test scores to PREDICTIONS/ and the model to
MODELS/, so the stage can be stopped and resumed: finished runs are skipped. If only the model is missing,
the run is trained again, checked against the saved cutoffs, metrics and scores, and only the model is
written; existing results are never overwritten. In a fresh clone the committed runs have no saved scores: then the
cutoffs and metrics are checked, and the scores are written together with the model.

    python -m src.modeling.train                         # everything
    python -m src.modeling.train --rounds 0 --seeds 0 --benign-frac 0.05 --out /tmp/smoke
"""
from __future__ import annotations

import argparse
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl

from src import config as C
from src.evaluation.metrics import cutoff_for_fpr, evaluate
from src.features import META, feature_set


@dataclass(frozen=True)
class Experiment:
    views: list[str]
    drop: list[str] = field(default_factory=list)     # columns removed from the feature set
    nonempty_only: bool = False                        # D-06 variant C: flows with >= 1 data packet


EXPERIMENTS: dict[str, Experiment] = {
    # D-12 confirmatory (D-06 variant A = current handling)
    "V1":       Experiment(["V1"]),
    "V1+V2":    Experiment(["V1", "V2"]),
    "V1+V3":    Experiment(["V1", "V3"]),
    "V1+V2+V3": Experiment(["V1", "V2", "V3"]),
    # D-06 sensitivity variants
    "V1+V2_B":  Experiment(["V1", "V2"], drop=["ppi_count"]),
    "V1_C":     Experiment(["V1"], nonempty_only=True),
    "V1+V2_C":  Experiment(["V1", "V2"], nonempty_only=True),
}


def load(benign_frac: float = 1.0) -> tuple[pl.DataFrame, np.ndarray, list[str], dict[str, list[str]]]:
    columns = json.loads(C.FEATURE_COLUMNS.read_text())
    feats = feature_set(columns, list(columns))
    df = pl.read_parquet(C.FEATURES, columns=META + feats).with_row_index("row")
    if benign_frac < 1.0:      # smoke tests only: keep all botnet, a fixed share of benign
        df = df.filter((pl.col("y") == 1) | (pl.col("row").hash(seed=0) % 10_000 < int(benign_frac * 10_000)))
    X = df.select(feats).to_numpy().astype(np.float32, copy=False)
    return df.drop(feats), X, feats, columns


def check_sampling(booster: lgb.Booster, n_train: int, params: dict) -> float:
    """D-14: prove from the fitted trees that row bagging happened (LightGBM ignores `bagging_fraction`
    without `bagging_freq`). Returns the mean share of training rows at the root of the first trees."""
    trees = booster.dump_model(num_iteration=10)["tree_info"]
    counts = [t["tree_structure"]["internal_count"] for t in trees if "internal_count" in t["tree_structure"]]
    share = float(np.mean(counts)) / n_train if counts else float("nan")
    if not abs(share - params["bagging_fraction"]) < 0.01:
        raise RuntimeError(f"row bagging not active: trees use {share:.3f} of the training rows, "
                           f"expected {params['bagging_fraction']}")
    return share


def check_reproduced(rec: dict, saved: dict, scores: np.ndarray, saved_scores: np.ndarray | None, tol: float = 1e-6) -> None:
    """A retrained model must give the saved cutoffs, metrics and botnet test scores, or it is not the same model."""
    keys = [k for k in saved if k.startswith(("cutoff@", "recall@", "realised_fpr@")) or k in ("pr_auc", "roc_auc")]
    bad = [k for k in keys if abs(rec[k] - saved[k]) > tol]
    if any(rec[k] != saved[k] for k in ("features", "lgbm_params", "benign_frac", "n_train", "n_val_benign")):
        bad.append("setup")
    if saved_scores is not None and (len(scores) != len(saved_scores) or np.abs(scores - saved_scores).max() > tol):
        bad.append("botnet scores")
    if bad:
        raise RuntimeError(f"{rec['experiment']} r{rec['round']} s{rec['seed']} does not reproduce the saved run: {bad}")


def save_model(booster: lgb.Booster, path: Path, X: np.ndarray, expected: np.ndarray) -> None:
    """Write the model, then reload it and require identical predictions before giving it its final name."""
    tmp = path.with_suffix(".tmp")
    booster.save_model(tmp)
    if not np.array_equal(lgb.Booster(model_file=tmp).predict(X), expected):
        raise RuntimeError(f"{path.name}: reloaded model predicts differently")
    tmp.rename(path)


def run(exp_names: list[str], rounds: list[int], seeds: list[int], benign_frac: float, out: Path) -> None:
    runs_dir, scores_dir = out / "runs", (out / "predictions" if out != C.RESULTS else C.PREDICTIONS)
    runs_dir.mkdir(parents=True, exist_ok=True)
    scores_dir.mkdir(parents=True, exist_ok=True)
    models_dir = out / "models" if out != C.RESULTS else C.MODELS
    models_dir.mkdir(parents=True, exist_ok=True)
    meta, X, feats, columns = load(benign_frac)
    col_idx = {c: i for i, c in enumerate(feats)}
    y, fold = meta["y"].to_numpy(), meta["fold"].to_numpy()
    nonempty = X[:, col_idx["ppi_count"]] >= 1
    print(f"loaded {len(y):,} flows ({int(y.sum()):,} botnet), {len(feats)} features", flush=True)

    for k in rounds:
        v = C.validation_fold(k)
        is_val = (y == 0) & (fold == v)
        is_test = fold == k
        is_train = ~is_test & ~is_val
        for name in exp_names:
            exp = EXPERIMENTS[name]
            todo = [s for s in seeds if not ((runs_dir / f"{name}__r{k}__s{s}.json").exists()
                                             and (models_dir / f"{name}__r{k}__s{s}.txt").exists())]
            if not todo:
                continue
            cols = [c for c in feature_set(columns, exp.views) if c not in exp.drop]
            ci = [col_idx[c] for c in cols]
            sub = nonempty if exp.nonempty_only else np.ones_like(y, dtype=bool)
            tr, va, te = (np.flatnonzero(m & sub) for m in (is_train, is_val, is_test))
            dtrain = lgb.Dataset(X[np.ix_(tr, ci)], y[tr], feature_name=cols, free_raw_data=False)
            Xva, Xte, yte = X[np.ix_(va, ci)], X[np.ix_(te, ci)], y[te]
            for s in todo:
                t0 = time.perf_counter()
                params = {**C.LGBM_PARAMS, "bagging_seed": s, "feature_fraction_seed": s}
                booster = lgb.train(params, dtrain)
                t_train = time.perf_counter() - t0
                bagged_share = check_sampling(booster, len(tr), params)
                p_va, p_te = booster.predict(Xva), booster.predict(Xte)
                cutoffs = {f: cutoff_for_fpr(p_va, f) for f in C.TARGET_FPRS}
                rec = {"experiment": name, "round": k, "seed": s, "validation_fold": v,
                       "features": cols, "n_features": len(cols), "benign_frac": benign_frac,
                       "lgbm_params": C.LGBM_PARAMS, "bagged_row_share": round(bagged_share, 4),
                       "n_train": int(len(tr)), "n_train_botnet": int(y[tr].sum()),
                       "n_val_benign": int(len(va)), "train_seconds": round(t_train, 1),
                       **evaluate(cutoffs, p_te, yte)}
                bot = yte == 1
                run_id = f"{name}__r{k}__s{s}"
                run_json, scores_file = runs_dir / f"{run_id}.json", scores_dir / f"{run_id}.parquet"
                bot_scores = p_te[bot].astype(np.float32)
                score_table = pl.DataFrame({"row": meta["row"].to_numpy()[te][bot], "score": bot_scores})
                if run_json.exists():                      # results exist, model missing: verify, then save the model
                    saved_scores = pl.read_parquet(scores_file)["score"].to_numpy() if scores_file.exists() else None
                    check_reproduced(rec, json.loads(run_json.read_text()), bot_scores, saved_scores)
                    if saved_scores is None:
                        score_table.write_parquet(scores_file)
                    save_model(booster, models_dir / f"{run_id}.txt", Xva[:50_000], p_va[:50_000])
                    print(f"r{k} s{s} {name:9s} reproduced, model saved ({t_train:.0f}s)", flush=True)
                    continue
                save_model(booster, models_dir / f"{run_id}.txt", Xva[:50_000], p_va[:50_000])
                score_table.write_parquet(scores_file)
                run_json.write_text(json.dumps(rec, indent=1))
                print(f"r{k} s{s} {name:9s} recall@0.1%={rec['recall@0.001']:.4f} "
                      f"realised_fpr={rec['realised_fpr@0.001']:.5f} pr_auc={rec['pr_auc']:.4f} "
                      f"({t_train:.0f}s)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--experiments", nargs="+", default=list(EXPERIMENTS))
    ap.add_argument("--rounds", nargs="+", type=int, default=list(range(C.N_FOLDS)))
    ap.add_argument("--seeds", nargs="+", type=int, default=C.SEEDS)
    ap.add_argument("--benign-frac", type=float, default=1.0)
    ap.add_argument("--out", type=Path, default=C.RESULTS)
    a = ap.parse_args()
    run(a.experiments, a.rounds, a.seeds, a.benign_frac, a.out)


if __name__ == "__main__":
    main()
