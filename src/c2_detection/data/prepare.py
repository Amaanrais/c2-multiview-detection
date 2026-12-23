"""Build the pipeline v2 flow table: filters, orientation, warm-up flags and folds.

Returns one table with both classes and a report of what every step removed or changed,
so the numbers can go straight into docs/decision_log.md.
"""
from __future__ import annotations

from datetime import timedelta

import polars as pl

from c2_detection import config as C
from c2_detection.data import (fix_direction_token, keep_tcp, keep_two_sided, load_benign_blocks,
                               load_botnet, mark_botnet_warmup, orient_client_to_server)
from c2_detection.evaluation.folds import assign_c2_folds, c2_server_per_capture

KEEP = ["SRC_IP", "SRC_PORT", "DST_IP", "DST_PORT", "TIME_FIRST", "TIME_LAST",
        "PACKETS", "PACKETS_REV", "BYTES", "BYTES_REV", "TCP_FLAGS", "TCP_FLAGS_REV",
        "PPI_PKT_TIMES", "PPI_PKT_LENGTHS", "PPI_PKT_DIRECTIONS", "PPI_PKT_FLAGS"]


def _empty_share(df: pl.DataFrame) -> float:
    return float((df["PPI_PKT_LENGTHS"] == "[]").mean()) if df.height else float("nan")


def build(evaluation: timedelta = C.EVAL) -> tuple[pl.DataFrame, dict]:
    rep: dict = {}

    # ---- botnet: warm-up and folds are decided on the raw captures (capture start, C2 group sizes)
    bot = load_botnet(C.BOTNET_DIR)
    rep["botnet_raw"] = bot.height
    c2 = c2_server_per_capture(bot)
    bot = bot.with_columns(pl.col("capture").replace_strict(c2).alias("c2_group"))
    c2_fold = assign_c2_folds(bot, C.N_FOLDS)
    bot = bot.with_columns(pl.col("c2_group").replace_strict(c2_fold, return_dtype=pl.Int64).alias("fold"),
                           pl.lit(None, dtype=pl.String).alias("block"))
    bot = mark_botnet_warmup(bot, C.WARMUP)
    rep["botnet_flows_per_fold_raw"] = dict(sorted(bot.group_by("fold").len().iter_rows()))
    rep["n_c2_groups"] = len(set(c2.values()))

    # ---- benign: extracted TCP blocks (D-08), warm-up flags
    ben = load_benign_blocks(C.BLOCKS, C.BLOCK_DIR, C.WARMUP, evaluation)
    ben = ben.with_columns(pl.lit("benign").alias("capture"), pl.lit(None, dtype=pl.String).alias("c2_group"))

    out = []
    for name, df in (("botnet", bot), ("benign", ben)):
        r = {"start": df.height}
        df, r["dash_dash_rows (D-17)"] = fix_direction_token(df)
        df = keep_tcp(df);                     r["after_tcp (D-05)"] = df.height
        r["one_sided_share_before_D-11"] = float((df["PACKETS_REV"] == 0).mean())
        df = keep_two_sided(df);               r["after_two_sided (D-11)"] = df.height
        df, r["flipped_to_client_source (D-11)"] = orient_client_to_server(df)
        r["warmup_flows"] = int(df["warmup"].sum())
        r["eval_flows"] = int((~df["warmup"]).sum())
        r["empty_ppi_share_eval (D-06)"] = _empty_share(df.filter(~pl.col("warmup")))
        rep[name] = r
        out.append(df.select(KEEP + ["capture", "c2_group", "block", "fold", "warmup"])
                     .with_columns(pl.lit(int(name == "botnet")).alias("y")))

    flows = pl.concat(out)
    ev = flows.filter(~pl.col("warmup"))
    rep["eval_flows_per_fold"] = {
        int(k): {"botnet": int(b), "benign": int(n)}
        for k, b, n in ev.group_by("fold").agg((pl.col("y") == 1).sum().alias("botnet"), (pl.col("y") == 0).sum().alias("benign"))
                         .sort("fold").iter_rows()}
    rep["benign_per_block"] = {
        b: {"eval": int(e), "warmup": int(w)}
        for b, e, w in flows.filter(pl.col("y") == 0).group_by("block")
                            .agg((~pl.col("warmup")).sum().alias("eval"), pl.col("warmup").sum().alias("warmup_n")).sort("block").iter_rows()}
    return flows, rep
