"""V3 — multi-flow timing: how often and how regularly the same host pair reconnects.

Computed over ALL flows (warm-up included) so that warm-up flows provide history; warm-up rows are
dropped afterwards by the caller (D-08). History never crosses a capture or a benign block.
Same 7 features as the original pipeline.
"""
from __future__ import annotations

import polars as pl

NAME = "V3"
NEEDS_HISTORY = True     # computed on warm-up + evaluation flows
LOOKBACK = "900s"        # 15-minute look-back (= warm-up, D-08)
SHORT = "300s"
MAX_GAP_S = 900.0        # gaps longer than the look-back are treated as "no recent previous flow"


def build(flows: pl.DataFrame) -> pl.DataFrame:
    """Returns features in the same row order as `flows`."""
    pair = ["_scope", "SRC_IP", "DST_IP"]
    d = (flows.select("SRC_IP", "DST_IP", "TIME_FIRST", "BYTES",
                      pl.coalesce("block", "capture").alias("_scope"))
              .with_row_index("_row")
              .sort(pair + ["TIME_FIRST"], maintain_order=True))   # ties keep file order, as in the original
    gap = (pl.col("TIME_FIRST").diff().dt.total_microseconds() / 1e6).over(pair)
    d = d.with_columns(pl.when(gap > MAX_GAP_S).then(None).otherwise(gap).alias("gap"),
                       pl.lit(1.0).alias("one"),
                       pl.col("BYTES").cast(pl.Float64).alias("b"))

    def roll(col: str, how: str, window: str = LOOKBACK, min_samples: int = 1) -> pl.Expr:
        fn = getattr(pl.col(col), f"rolling_{how}_by")
        return fn("TIME_FIRST", window_size=window, min_samples=min_samples).over(pair)

    d = d.with_columns(
        pl.col("gap").fill_null(-1).alias("gap_prev"),
        roll("gap", "mean").fill_null(-1).fill_nan(-1).alias("gap_mean"),
        roll("gap", "std", min_samples=2).fill_null(-1).fill_nan(-1).alias("gap_std"),
        roll("b", "std", min_samples=2).fill_null(-1).fill_nan(-1).alias("bytes_std"),
        roll("one", "sum", window=SHORT).alias("n_5min"),
        roll("one", "sum").alias("n_15min"),
    ).with_columns(
        # -1 when there is no std (fewer than 2 gaps). The original pipeline divided the -1 placeholder
        # by the mean, giving small negative values instead of -1; fixed here.
        pl.when((pl.col("gap_mean") > 0) & (pl.col("gap_std") >= 0)).then(pl.col("gap_std") / pl.col("gap_mean"))
          .otherwise(None).fill_null(-1).alias("gap_cv"),
    )
    cols = ["gap_prev", "gap_mean", "gap_std", "gap_cv", "bytes_std", "n_5min", "n_15min"]
    return d.sort("_row").select(cols)
