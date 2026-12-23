"""Stage 3: train and evaluate every experiment over 5 rounds x 5 seeds (D-09, D-10, D-12, D-06).

Round k: test = fold k; validation = benign blocks of fold (k+1) mod 5, used only to choose cutoffs;
training = everything else (botnet of the validation fold included, D-10).

Each run writes one JSON of metrics to RESULTS/runs/ and the botnet test scores to SCORES/, so the
stage can be stopped and resumed: finished runs are skipped.

    python -m c2_detection.models.run                         # everything
    python -m c2_detection.models.run --rounds 0 --seeds 0 --benign-frac 0.05 --out /tmp/smoke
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

from c2_detection import config as C
from c2_detection.evaluation.metrics import cutoff_for_fpr, evaluate
from c2_detection.features import META, feature_set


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


def run(exp_names: list[str], rounds: list[int], seeds: list[int], benign_frac: float, out: Path) -> None:
    runs_dir, scores_dir = out / "runs", (out / "scores" if out != C.RESULTS else C.SCORES)
    runs_dir.mkdir(parents=True, exist_ok=True)
    scores_dir.mkdir(parents=True, exist_ok=True)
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
            todo = [s for s in seeds if not (runs_dir / f"{name}__r{k}__s{s}.json").exists()]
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
                pl.DataFrame({"row": meta["row"].to_numpy()[te][bot], "score": p_te[bot].astype(np.float32)}) \
                  .write_parquet(scores_dir / f"{name}__r{k}__s{s}.parquet")
                (runs_dir / f"{name}__r{k}__s{s}.json").write_text(json.dumps(rec, indent=1))
                print(f"r{k} s{s} {name:9s} recall@0.1%={rec['recall@0.001']:.4f} "
                      f"realised_fpr={rec['realised_fpr@0.001']:.5f} pr_auc={rec['pr_auc']:.4f} "
                      f"({t_train:.0f}s)", flush=True)


def collect(out: Path = C.RESULTS) -> pl.DataFrame:
    """All finished runs as one table (feature lists dropped). Refuses to mix model settings (D-12, D-14)."""
    recs = [json.loads(p.read_text()) for p in sorted((out / "runs").glob("*.json"))]
    if len({json.dumps(r["lgbm_params"], sort_keys=True) for r in recs}) > 1:
        raise RuntimeError("runs were made with different LightGBM settings; D-12 requires one configuration")
    for r in recs:
        r.pop("features", None)
        r.pop("lgbm_params", None)
    return pl.DataFrame(recs)


def per_family(exp: str, rounds_seeds: pl.DataFrame, out: Path = C.RESULTS, fpr: float = C.MAIN_FPR) -> pl.DataFrame:
    """Recall per malware family at a target FPR for one experiment, averaged over seeds."""
    scores_dir = out / "scores" if out != C.RESULTS else C.SCORES
    meta = pl.read_parquet(C.FEATURES, columns=["capture"]).with_row_index("row")
    parts = []
    for r in rounds_seeds.filter(pl.col("experiment") == exp).iter_rows(named=True):
        s = pl.read_parquet(scores_dir / f"{exp}__r{r['round']}__s{r['seed']}.parquet")
        parts.append(s.with_columns((pl.col("score") > r[f"cutoff@{fpr:g}"]).alias("hit"),
                                    pl.lit(r["round"]).alias("round"), pl.lit(r["seed"]).alias("seed")))
    hits = pl.concat(parts).join(meta, on="row").with_columns(
        pl.col("capture").replace_strict(C.FAMILY).alias("family"))
    return (hits.group_by("family", "seed").agg(pl.col("hit").mean().alias("recall"), pl.len().alias("n"))
                .group_by("family").agg(pl.col("recall").mean(), pl.col("n").first())
                .sort("family"))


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
