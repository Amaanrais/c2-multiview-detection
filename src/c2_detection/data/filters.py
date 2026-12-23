"""Row filters and per-flow corrections. D-17 (replaces D-03), D-05, D-11 in docs/decision_log.md."""
from __future__ import annotations

import polars as pl

TCP = 6
# column pairs swapped when a flow is re-oriented (D-11)
SWAP_PAIRS = [("SRC_IP", "DST_IP"), ("SRC_PORT", "DST_PORT"), ("PACKETS", "PACKETS_REV"),
              ("BYTES", "BYTES_REV"), ("TCP_FLAGS", "TCP_FLAGS_REV")]


def fix_direction_token(df: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """D-17: '--1' is a negated '-1', so it means '1'. Verified against the raw PCAPs
    (scripts/check_exporter_cc25.py). Returns the frame and the number of rows that contained '--1'."""
    n = int(df["PPI_PKT_DIRECTIONS"].str.contains("--", literal=True).sum())
    df = df.with_columns(pl.col("PPI_PKT_DIRECTIONS").str.replace_all("--", "", literal=True))
    left = set(df["PPI_PKT_DIRECTIONS"].str.strip_chars("[]").str.split("|").explode().unique().to_list()) - {"1", "-1", "", None}
    if left:
        raise ValueError(f"unexpected packet direction tokens: {left}")
    return df, n


def keep_tcp(df: pl.DataFrame) -> pl.DataFrame:
    """D-05."""
    return df.filter(pl.col("PROTOCOL") == TCP)


def keep_two_sided(df: pl.DataFrame) -> pl.DataFrame:
    """D-11 step 1."""
    return df.filter(pl.col("PACKETS_REV") > 0)


def orient_client_to_server(df: pl.DataFrame) -> tuple[pl.DataFrame, int]:
    """D-11 step 2: if the source port is a service port (<1024) and the destination port is not,
    the server is the source; swap both sides and flip every packet direction."""
    flip = (pl.col("SRC_PORT") < 1024) & (pl.col("DST_PORT") >= 1024)
    n = int(df.select(flip.sum()).item())
    swapped = []
    for a, b in SWAP_PAIRS:
        swapped += [pl.when(flip).then(pl.col(b)).otherwise(pl.col(a)).alias(a),
                    pl.when(flip).then(pl.col(a)).otherwise(pl.col(b)).alias(b)]
    negated = (pl.lit("[")
               + pl.col("PPI_PKT_DIRECTIONS").str.strip_chars("[]").str.split("|")
                 .list.eval(-pl.element().cast(pl.Int64, strict=False))
                 .list.eval(pl.element().cast(pl.String))
                 .list.join("|")
               + pl.lit("]"))
    swapped.append(pl.when(flip & (pl.col("PPI_PKT_DIRECTIONS") != "[]"))
                   .then(negated).otherwise(pl.col("PPI_PKT_DIRECTIONS")).alias("PPI_PKT_DIRECTIONS"))
    return df.with_columns(swapped), n
