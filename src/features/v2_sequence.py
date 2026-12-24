"""V2 — within-flow sequence: sizes, directions and timing of the first N data packets.

Same 24 features as the original pipeline, computed with vectorised list operations.
Empty packet lists give zeros and `ppi_count = 0`; how that is handled in evaluation is D-06.
"""
from __future__ import annotations

import polars as pl

NAME = "V2"
NEEDS_HISTORY = False
N = 10          # first N data packets (original pipeline value; rationale still to document)


def _ints(col: str) -> pl.Expr:
    """'[a|b|c]' -> list[int]; '[]' -> empty list."""
    s = pl.col(col).str.strip_chars("[]")
    return (pl.when(s == "").then(pl.lit([], dtype=pl.List(pl.String))).otherwise(s.str.split("|"))
              .list.eval(pl.element().cast(pl.Int64)))


def _times(col: str) -> pl.Expr:
    s = pl.col(col).str.strip_chars("[]")
    return (pl.when(s == "").then(pl.lit([], dtype=pl.List(pl.String))).otherwise(s.str.split("|"))
              .list.eval(pl.element().str.to_datetime(time_unit="us", strict=False)))


def build(flows: pl.DataFrame) -> pl.DataFrame:
    df = flows.select(
        _ints("PPI_PKT_LENGTHS").alias("L"),
        _ints("PPI_PKT_DIRECTIONS").alias("D"),
        _times("PPI_PKT_TIMES").list.drop_nulls().alias("T"),
    )
    df = df.with_columns(
        (pl.col("L").list.eval(pl.element().cast(pl.Float64))).alias("Lf"),
        # signed length = length x direction, element-wise
        pl.struct("L", "D").map_batches(
            lambda s: s.struct.field("L").list.head(N) * s.struct.field("D").list.head(N),
            return_dtype=pl.List(pl.Int64)).alias("S"),
        pl.col("T").list.diff().list.slice(1)
          .list.eval(pl.element().dt.total_microseconds() / 1e6).alias("IAT"),
    )
    out = [pl.col("S").list.get(i, null_on_oob=True).fill_null(0).cast(pl.Float64).alias(f"len_{i}")
           for i in range(N)]
    out += [pl.col("IAT").list.get(i, null_on_oob=True).fill_null(0).alias(f"iat_{i}") for i in range(N - 1)]
    out += [
        pl.col("L").list.len().cast(pl.Float64).alias("ppi_count"),
        pl.col("Lf").list.mean().fill_null(0).alias("len_mean"),
        pl.col("Lf").list.std(ddof=0).fill_null(0).alias("len_std"),
        pl.col("D").list.diff().list.slice(1).list.eval((pl.element() != 0).cast(pl.Int64))
          .list.sum().fill_null(0).cast(pl.Float64).alias("dir_changes"),
        pl.col("IAT").list.mean().fill_null(0).alias("iat_mean"),
    ]
    return df.select(out)
