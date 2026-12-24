"""Read CESNET-CC25 IP-flow CSVs into typed polars frames."""
from __future__ import annotations

from pathlib import Path

import polars as pl

INT_COLS = ["SRC_PORT", "DST_PORT", "PROTOCOL", "PACKETS", "PACKETS_REV",
            "BYTES", "BYTES_REV", "TCP_FLAGS", "TCP_FLAGS_REV"]


def clean(df: pl.DataFrame) -> pl.DataFrame:
    """Strip the '<type> ' prefix from column names and cast types."""
    df = df.rename({c: c.split()[-1] for c in df.columns})
    return df.with_columns(
        [pl.col(c).cast(pl.Int64) for c in INT_COLS]
        + [pl.col("TIME_FIRST").str.to_datetime(time_unit="us"),
           pl.col("TIME_LAST").str.to_datetime(time_unit="us")]
    )


def read_flows(path: str | Path) -> pl.DataFrame:
    return clean(pl.read_csv(path, infer_schema=False))


def load_botnet(botnet_dir: Path) -> pl.DataFrame:
    """All botnet captures (train + test files of each capture), with a `capture` column."""
    parts = []
    for f in sorted(botnet_dir.glob("*/*.csv")):
        if f.name.startswith("._"):
            continue
        parts.append(read_flows(f).with_columns(pl.lit(f.parent.name).alias("capture")))
    return pl.concat(parts)
