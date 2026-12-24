"""V1 — flow summary: one row of aggregate counts per flow (baseline view).

Same features as the original pipeline except `protocol`, which is constant after the TCP filter (D-05).
"""
from __future__ import annotations

import polars as pl

NAME = "V1"
NEEDS_HISTORY = False


def build(flows: pl.DataFrame) -> pl.DataFrame:
    dur = (pl.col("TIME_LAST") - pl.col("TIME_FIRST")).dt.total_microseconds() / 1e6
    return flows.select(
        dur.alias("duration"),
        pl.col("PACKETS").alias("pkts"),
        pl.col("PACKETS_REV").alias("pkts_rev"),
        pl.col("BYTES").alias("bytes"),
        pl.col("BYTES_REV").alias("bytes_rev"),
        (pl.col("BYTES") / (pl.col("BYTES_REV") + 1)).alias("byte_ratio"),
        (pl.col("PACKETS") / (pl.col("PACKETS_REV") + 1)).alias("pkt_ratio"),
        (pl.col("BYTES") / pl.col("PACKETS").clip(lower_bound=1)).alias("mean_pkt"),
        (pl.col("BYTES_REV") / pl.col("PACKETS_REV").clip(lower_bound=1)).alias("mean_pkt_rev"),
        ((pl.col("BYTES") + pl.col("BYTES_REV")) / (dur + 1e-3)).alias("bytes_per_s"),
        pl.col("TCP_FLAGS").alias("tcp_flags"),
        pl.col("TCP_FLAGS_REV").alias("tcp_flags_rev"),
    )
