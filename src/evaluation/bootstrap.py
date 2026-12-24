"""Exploratory paired bootstrap over C2 groups (D-14, D-16). It never changes a D-12 verdict.

Flows of one C2 server are not independent, so whole C2 groups are resampled. Every draw uses the same
groups for both feature sets (paired). Models and cutoffs stay fixed: the interval covers which C2 servers
are in the test data, not retraining or the choice of benign traffic.

Three estimands, for the difference in recall at a target FPR (recall averaged over seeds first):
  flow   27 groups resampled together, every flow counts equally
  group  27 groups resampled together, every C2 server counts equally
  fold   groups resampled within their fold, mean of the 5 fold recalls (the D-12 statistic). Fold 0 holds
         a single C2 group and therefore contributes no variation: this interval is too narrow.
"""
from __future__ import annotations

import numpy as np
import polars as pl

from src import config as C
from src.evaluation.judge import CONFIRMATORY


def group_recall(runs: pl.DataFrame, experiments: list[str], fpr: float = C.MAIN_FPR) -> pl.DataFrame:
    """One row per C2 group: fold, number of flows, and seed-averaged recall for each experiment."""
    meta = pl.read_parquet(C.FEATURES, columns=["c2_group"]).with_row_index("row")
    parts = []
    for r in runs.filter(pl.col("experiment").is_in(experiments)).iter_rows(named=True):
        s = pl.read_parquet(C.PREDICTIONS / f"{r['experiment']}__r{r['round']}__s{r['seed']}.parquet")
        parts.append(s.join(meta, on="row").group_by("c2_group")
                      .agg((pl.col("score") > r[f"cutoff@{fpr:g}"]).mean().alias("recall"), pl.len().alias("n"))
                      .with_columns(pl.lit(r["experiment"]).alias("experiment"), pl.lit(r["round"]).alias("fold")))
    return (pl.concat(parts).group_by("fold", "c2_group", "n", "experiment").agg(pl.col("recall").mean())
              .pivot(on="experiment", index=["fold", "c2_group", "n"], values="recall")
              .select("fold", "c2_group", "n", *experiments).sort("fold", "c2_group"))   # fixed column order


def _stat(w: np.ndarray, d: np.ndarray, n: np.ndarray, fold: np.ndarray, kind: str) -> np.ndarray:
    """Weighted difference for each row of group counts `w` (draws x groups)."""
    if kind == "group":
        return w @ d / w.sum(1)
    if kind == "flow":
        return w @ (n * d) / (w @ n)
    return np.mean([(w[:, m] @ (n * d)[m]) / (w[:, m] @ n[m]) for m in (fold == k for k in np.unique(fold))], axis=0)


def bootstrap(groups: pl.DataFrame, exp: str, base: str, kind: str, n_boot: int = 10_000, seed: int = 0) -> dict:
    d = (groups[exp] - groups[base]).to_numpy()
    n, fold = groups["n"].to_numpy().astype(float), groups["fold"].to_numpy()
    g, rng = len(d), np.random.default_rng(seed)
    if kind == "fold":
        w = np.zeros((n_boot, g))
        for k in np.unique(fold):
            ix = np.flatnonzero(fold == k)
            w[:, ix] = rng.multinomial(len(ix), np.full(len(ix), 1 / len(ix)), size=n_boot)
    else:
        w = rng.multinomial(g, np.full(g, 1 / g), size=n_boot).astype(float)
    b = _stat(w, d, n, fold, kind)
    lo, hi = np.quantile(b, [0.025, 0.975])
    return {"comparison": f"{exp} vs {base}", "estimand": kind, "diff": float(_stat(np.ones((1, g)), d, n, fold, kind)[0]),
            "ci_low": float(lo), "ci_high": float(hi), "share_draws_positive": float((b > 0).mean())}


def bootstrap_table(groups: pl.DataFrame, **kw) -> pl.DataFrame:
    return pl.DataFrame([bootstrap(groups, e, b, k, **kw) for e, b in CONFIRMATORY for k in ("flow", "group", "fold")])


def leave_one_out(groups: pl.DataFrame, exp: str, base: str = "V1", kind: str = "fold") -> pl.DataFrame:
    """Difference after removing each C2 group in turn, without retraining. Under `fold`, removing the only
    group of a fold drops that fold from the mean."""
    rows = []
    for g in groups["c2_group"]:
        s = groups.filter(pl.col("c2_group") != g)
        d, n, f = (s[exp] - s[base]).to_numpy(), s["n"].to_numpy().astype(float), s["fold"].to_numpy()
        rows.append({"removed": g, "diff": float(_stat(np.ones((1, len(d))), d, n, f, kind)[0])})
    return pl.DataFrame(rows).sort("diff")
