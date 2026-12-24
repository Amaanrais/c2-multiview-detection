"""The rules fixed in D-12 (real gain) and D-06 (empty packet lists), applied to the per-run table.

`runs` has one row per (experiment, round, seed) with columns `experiment`, `round`, `seed` and metrics.
"""
from __future__ import annotations

import polars as pl

MAIN = "recall@0.001"                                   # D-12 point 1


def compare(runs: pl.DataFrame, exp: str, base: str, metric: str = MAIN) -> dict:
    """D-12 point 4. Per round: mean over seeds of (exp - base), paired by seed.
    Seed SD: SD across seeds of `base` within a round, averaged over rounds."""
    a = runs.filter(pl.col("experiment") == exp).select("round", "seed", pl.col(metric).alias("e"))
    b = runs.filter(pl.col("experiment") == base).select("round", "seed", pl.col(metric).alias("b"))
    j = a.join(b, on=["round", "seed"], how="inner")
    per_round = (j.group_by("round").agg((pl.col("e") - pl.col("b")).mean().alias("diff"),
                                         pl.col("e").mean().alias(exp), pl.col("b").mean().alias(base),
                                         pl.len().alias("n_seeds"))
                  .sort("round"))
    seed_sd = float(b.group_by("round").agg(pl.col("b").std(ddof=1)).get_column("b").mean())
    d = per_round["diff"]
    mean, n_pos, n_neg, n = float(d.mean()), int((d > 0).sum()), int((d < 0).sum()), d.len()
    need = n - 1                                         # "at least 4 of 5 folds"
    if mean > 0 and n_pos >= need and mean > 2 * seed_sd:
        verdict = "real gain"
    elif mean < 0 and n_neg >= need and -mean > 2 * seed_sd:
        verdict = "real loss"
    else:
        verdict = "no clear gain"
    return {"comparison": f"{exp} vs {base}", "metric": metric, "mean_diff": mean,
            "rounds_positive": n_pos, "rounds_negative": n_neg, "n_rounds": n,
            "base_seed_sd": seed_sd, "threshold_2sd": 2 * seed_sd, "verdict": verdict,
            "per_round": per_round.to_dicts()}


CONFIRMATORY = [("V1+V2", "V1"), ("V1+V3", "V1"), ("V1+V2+V3", "V1")]   # D-12 point 2


def confirmatory(runs: pl.DataFrame, metric: str = MAIN) -> list[dict]:
    return [compare(runs, e, b, metric) for e, b in CONFIRMATORY]


def d06(runs: pl.DataFrame, metric: str = MAIN) -> dict:
    """D-06 step 3 with D-12 point 5. Variant A: V1+V2 vs V1. B: V1+V2 without ppi_count vs V1.
    C: both on flows with >= 1 data packet; its baseline (and seed SD) is V1 on that subset."""
    res = {"A": compare(runs, "V1+V2", "V1", metric),
           "B": compare(runs, "V1+V2_B", "V1", metric),
           "C": compare(runs, "V1+V2_C", "V1_C", metric)}
    gain_a = res["A"]["mean_diff"]
    shrinks = {v: (res[v]["verdict"] != "real gain") or (res[v]["mean_diff"] < 0.5 * gain_a) for v in ("B", "C")}
    if res["A"]["verdict"] != "real gain":
        outcome = "V2 shows no real gain in variant A; the D-06 rule has nothing to protect. Report all three."
    elif any(shrinks.values()):
        outcome = "Gain shrinks substantially in " + ", ".join(v for v, s in shrinks.items() if s) + \
                  ": adopt C as the main setting, report A as comparison."
    else:
        outcome = "Gain similar across A, B and C: keep A and report the check."
    return {"variants": res, "shrinks_substantially": shrinks, "outcome": outcome}
