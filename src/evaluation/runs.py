"""Read the saved training runs (reports/results/runs/) as tables."""
from __future__ import annotations

import json
from pathlib import Path

import polars as pl

from src import config as C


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
    scores_dir = out / "predictions" if out != C.RESULTS else C.PREDICTIONS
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
