"""Fold assignment: whole C2 groups (D-07, D-10). Benign blocks carry their fold in config."""
from __future__ import annotations

import polars as pl


def c2_server_per_capture(bot: pl.DataFrame) -> dict[str, str]:
    """C2 server of a capture = its most common external (non-10.x) IP, as in c2_pipeline.ipynb §5."""
    ext = pl.concat([
        bot.select("capture", pl.col("SRC_IP").alias("ip")),
        bot.select("capture", pl.col("DST_IP").alias("ip")),
    ]).filter(~pl.col("ip").str.starts_with("10."))
    top = (ext.group_by("capture", "ip").len()
              .sort(["capture", "len", "ip"], descending=[False, True, False])
              .group_by("capture", maintain_order=True).first())
    return dict(zip(top["capture"], top["ip"]))


def assign_c2_folds(bot: pl.DataFrame, n_folds: int) -> dict[str, int]:
    """D-07/D-10: largest C2 group first, each to the fold with the fewest botnet flows so far.
    Sizes are counted on all botnet flows, as in the original pipeline."""
    sizes = (bot.group_by("c2_group").len()
                .sort(["len", "c2_group"], descending=[True, False]))
    load = [0] * n_folds
    out = {}
    for grp, n in sizes.iter_rows():
        k = min(range(n_folds), key=lambda i: load[i])
        out[grp] = k
        load[k] += n
    return out
