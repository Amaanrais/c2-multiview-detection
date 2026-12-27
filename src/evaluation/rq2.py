"""RQ2 by the rules of D-22: detection delay, compute/state cost, evasion. Uses saved models; nothing is trained.

    python -m src.evaluation.rq2 check       # clean condition must reproduce all saved recalls
    python -m src.evaluation.rq2 delay       # -> reports/results/rq2_delay.csv, rq2_cold_start.csv
    python -m src.evaluation.rq2 evasion     # -> reports/results/rq2_evasion.csv
    POLARS_MAX_THREADS=1 python -m src.evaluation.rq2 cost       # -> reports/results/rq2_cost.csv, rq2_state.json
"""
from __future__ import annotations

import json
import os
import sys
import time

import numpy as np
import polars as pl

from src import config as C
from src.features import VIEWS, build_features
from src.modeling.predict import load_model, predict

SETS = ["V1", "V1+V2", "V1+V3", "V1+V2+V3"]
MSS = 1460                    # largest TCP payload in the data
MAX_IAT_S = 30.0              # exporter inactive timeout: a longer pause would end the flow
COST_BLOCK = "b1425_afternoon"
# condition: (largest padding in bytes, jitter fraction)
CONDITIONS = {"clean": (0, 0.0), "pad64": (64, 0.0), "pad256": (256, 0.0),
              "jitter20": (0, 0.2), "jitter50": (0, 0.5), "pad256+jitter50": (256, 0.5)}


def botnet_flows() -> pl.DataFrame:
    return pl.read_parquet(C.FLOWS).filter(pl.col("y") == 1)


# ---- evasion: change raw flow records, then recompute every feature with the normal pipeline code
def pad(flows: pl.DataFrame, max_bytes: int, rng: np.random.Generator) -> pl.DataFrame:
    """Add 0..max_bytes to every listed data packet and the same amount to the flow's byte count."""
    f = flows.with_row_index("_i")
    p = (f.filter(pl.col("PPI_PKT_LENGTHS") != "[]")
          .select("_i", *(pl.col(c).str.strip_chars("[]").str.split("|") for c in ("PPI_PKT_LENGTHS", "PPI_PKT_DIRECTIONS")))
          .explode("PPI_PKT_LENGTHS", "PPI_PKT_DIRECTIONS").cast({"PPI_PKT_LENGTHS": pl.Int64, "PPI_PKT_DIRECTIONS": pl.Int64}))
    p = p.with_columns(pl.Series("r", rng.integers(0, max_bytes + 1, p.height)))
    p = p.with_columns(pl.min_horizontal("r", (MSS - pl.col("PPI_PKT_LENGTHS")).clip(lower_bound=0)).alias("add"))
    g = p.group_by("_i", maintain_order=True).agg(
        (pl.lit("[") + (pl.col("PPI_PKT_LENGTHS") + pl.col("add")).cast(pl.String).str.join("|") + pl.lit("]")).first().alias("_len"),
        pl.col("add").filter(pl.col("PPI_PKT_DIRECTIONS") > 0).sum().alias("_fwd"),
        pl.col("add").filter(pl.col("PPI_PKT_DIRECTIONS") < 0).sum().alias("_rev"))
    return (f.join(g, on="_i", how="left", maintain_order="left").with_columns(
                pl.coalesce("_len", "PPI_PKT_LENGTHS").alias("PPI_PKT_LENGTHS"),
                pl.col("BYTES") + pl.col("_fwd").fill_null(0),
                pl.col("BYTES_REV") + pl.col("_rev").fill_null(0))
             .select(flows.columns))


def jitter(flows: pl.DataFrame, frac: float, rng: np.random.Generator) -> pl.DataFrame:
    """Multiply gaps between flows of a host pair, and between data packets, by a random 1 +/- frac."""
    us = lambda e: e.dt.total_microseconds()
    f = flows.with_row_index("_i").with_columns(us(pl.col("TIME_LAST") - pl.col("TIME_FIRST")).alias("_dur"))

    # flow starts: rescale gaps in time order, keep the first flow of each pair where it was
    pair = ["capture", "SRC_IP", "DST_IP"]
    s = f.select("_i", *pair, "TIME_FIRST").sort(*pair, "TIME_FIRST", maintain_order=True)
    s = s.with_columns(pl.Series("k", rng.uniform(1 - frac, 1 + frac, s.height)))
    s = s.with_columns((us(pl.col("TIME_FIRST").diff()).over(pair).fill_null(0) * pl.col("k")).round().cast(pl.Int64).alias("g"))
    s = s.select("_i", (pl.col("TIME_FIRST").first().over(pair) + pl.duration(microseconds=pl.col("g").cum_sum().over(pair))).alias("_t0"))

    # packet times inside each flow
    fmt = "%Y-%m-%dT%H:%M:%S.%6f"
    q = (f.filter(pl.col("PPI_PKT_TIMES") != "[]")
          .select("_i", "TIME_FIRST", pl.col("PPI_PKT_TIMES").str.strip_chars("[]").str.split("|").alias("t")).explode("t")
          .with_columns(pl.col("t").str.to_datetime(time_unit="us")))
    q = q.with_columns(pl.Series("k", rng.uniform(1 - frac, 1 + frac, q.height)), us(pl.col("t").diff()).over("_i").fill_null(0).alias("old"))
    cap = pl.max_horizontal(pl.lit(int(MAX_IAT_S * 1e6)), "old")
    q = q.with_columns(pl.min_horizontal((pl.col("old") * pl.col("k")).round().cast(pl.Int64), cap).alias("new"))
    q = q.join(s, on="_i", how="left", maintain_order="left").with_columns(
        (pl.col("_t0") + us(pl.col("t").first().over("_i") - pl.col("TIME_FIRST")) * pl.duration(microseconds=1)
         + pl.duration(microseconds=pl.col("new").cum_sum().over("_i"))).alias("t2"))
    g = q.group_by("_i", maintain_order=True).agg(
        (pl.lit("[") + pl.col("t2").dt.strftime(fmt).str.join("|") + pl.lit("]")).first().alias("_times"),
        (pl.col("new").sum() - pl.col("old").sum()).alias("_stretch"))
    return (f.join(s, on="_i", how="left", maintain_order="left").join(g, on="_i", how="left", maintain_order="left")
             .with_columns(pl.coalesce("_times", "PPI_PKT_TIMES").alias("PPI_PKT_TIMES"), pl.col("_t0").alias("TIME_FIRST"),
                           (pl.col("_t0") + pl.duration(microseconds=(pl.col("_dur") + pl.col("_stretch").fill_null(0)).clip(lower_bound=0))).alias("TIME_LAST"))
             .select(flows.columns))


def attack(flows: pl.DataFrame, condition: str, seed: int) -> pl.DataFrame:
    max_bytes, frac = CONDITIONS[condition]
    rng = np.random.default_rng([seed, list(CONDITIONS).index(condition)])
    if max_bytes:
        flows = pad(flows, max_bytes, rng)
    return jitter(flows, frac, rng) if frac else flows


def recalls(feats: pl.DataFrame, condition: str, seed: int) -> list[dict]:
    rows = []
    for k in range(C.N_FOLDS):
        test = feats.filter(pl.col("fold") == k)
        for exp in SETS:
            hit = predict(test, exp, k, seed)[1]
            rows.append({"condition": condition, "experiment": exp, "round": k, "seed": seed, "n": len(hit), "recall": float(hit.mean())})
    return rows


def check() -> None:
    """D-22 control. Also sends the clean flows through both attack functions at strength zero."""
    flows = botnet_flows()
    rng = np.random.default_rng(0)
    for name, f in {"rebuilt": flows, "zero-strength attack": jitter(pad(flows, 0, rng), 0.0, rng)}.items():
        feats, _ = build_features(f)
        worst = max(abs(r["recall"] - load_model(r["experiment"], r["round"], s)[1][f"recall@{C.MAIN_FPR:g}"])
                    for s in C.SEEDS for r in recalls(feats, "clean", s))
        print(f"{name}: largest recall difference over {len(SETS) * C.N_FOLDS * len(C.SEEDS)} runs = {worst:.2e}", flush=True)
        if worst > 1e-12:
            raise RuntimeError("clean condition does not reproduce the saved runs")


def evasion() -> None:
    flows, rows = botnet_flows(), []
    for cond in CONDITIONS:
        for s in C.SEEDS:
            feats, _ = build_features(attack(flows, cond, s))
            rows += recalls(feats, cond, s)
        print(cond, "done", flush=True)
    pl.DataFrame(rows).write_csv(C.RESULTS / "rq2_evasion.csv")


# ---- delay
def delay() -> None:
    flows = botnet_flows()
    feats, _ = build_features(flows.with_columns(pl.lit(False).alias("warmup")))       # score warm-up flows too
    start = pl.col("TIME_FIRST").min().over("capture")
    sec = lambda e: e.dt.total_microseconds() / 1e6
    base = flows.select("capture", "fold", sec(pl.col("TIME_FIRST") - start).alias("t_start"), sec(pl.col("TIME_LAST") - start).alias("t_end"))
    first, cold = [], []
    for k in range(C.N_FOLDS):
        m = (feats["fold"] == k)
        test, b = feats.filter(m), base.filter(m)
        for exp in SETS:
            for s in C.SEEDS:
                d = b.with_columns(pl.Series("hit", predict(test, exp, k, s)[1]))
                tag = [pl.lit(exp).alias("experiment"), pl.lit(s).alias("seed")]
                first.append(d.group_by("capture").agg(
                    pl.col("t_end").filter("hit").min().alias("first_alarm_s"), pl.col("hit").sum().alias("n_alarms"),
                    pl.len().alias("n_flows"), pl.col("t_end").max().alias("capture_s")).select(*tag, pl.all()))
                cold.append(d.with_columns(pl.col("t_start").cut([60, 300, 900, 3600], labels=["<1min", "1-5min", "5-15min", "15-60min", ">60min"], left_closed=True)
                                           .cast(pl.String).alias("since_start"))
                             .group_by("capture", "since_start").agg(pl.col("hit").mean().alias("recall"), pl.len().alias("n")).select(*tag, pl.all()))
    pl.concat(first).sort("experiment", "seed", "capture").write_csv(C.RESULTS / "rq2_delay.csv")
    pl.concat(cold).sort("experiment", "seed", "capture", "since_start").write_csv(C.RESULTS / "rq2_cold_start.csv")


# ---- cost
def _median_time(fn, repeats: int = 5) -> float:
    ts = []
    for _ in range(repeats):
        t0 = time.perf_counter(); fn(); ts.append(time.perf_counter() - t0)
    return float(np.median(ts))


def _peak_overlap(start: np.ndarray, end: np.ndarray) -> int:
    """Largest number of intervals open at the same moment (an interval still counts at its own end time)."""
    t = np.concatenate([start, end]); d = np.concatenate([np.ones(len(start), int), -np.ones(len(end), int)])
    return int(np.cumsum(d[np.lexsort((-d, t))]).max())


def cost() -> None:
    if os.environ.get("POLARS_MAX_THREADS") != "1":
        raise SystemExit("set POLARS_MAX_THREADS=1 (D-22: one thread)")
    from src.dataset import fix_direction_token, keep_tcp, load_benign_blocks, orient_client_to_server
    flows = pl.read_parquet(C.FLOWS).filter(pl.col("block") == COST_BLOCK)
    rows = [{"stage": "extract", "name": v, "n_flows": flows.height,
             "us_per_flow": _median_time(lambda m=m: m.build(flows)) / flows.height * 1e6} for v, m in VIEWS.items()]
    feats, _ = build_features(flows)
    fold = feats["fold"][0]
    for exp in SETS:
        model, rec = load_model(exp, fold, 0)
        X = feats.select(rec["features"]).to_numpy().astype(np.float32)
        rows.append({"stage": "score", "name": exp, "n_flows": len(X),
                     "us_per_flow": _median_time(lambda: model.predict(X, num_threads=1)) / len(X) * 1e6})
    pl.DataFrame(rows).write_csv(C.RESULTS / "rq2_cost.csv")

    raw = load_benign_blocks([b for b in C.BLOCKS if b.name == COST_BLOCK], C.BLOCK_DIR, C.WARMUP, C.EVAL)
    raw, _ = orient_client_to_server(keep_tcp(fix_direction_token(raw)[0]))
    t0, t1 = (raw[c].dt.epoch("us").to_numpy() for c in ("TIME_FIRST", "TIME_LAST"))
    look = int(C.WARMUP.total_seconds() * 1e6)
    pair = raw.select("SRC_IP", "DST_IP", "TIME_FIRST").sort("SRC_IP", "DST_IP", "TIME_FIRST")
    # a pair needs state until 15 min after its latest flow: merge overlapping look-backs of the same pair
    p = pair.with_columns((pl.col("TIME_FIRST").diff().dt.total_microseconds().over("SRC_IP", "DST_IP") > look).fill_null(True).cum_sum().alias("run"))
    p = p.group_by("SRC_IP", "DST_IP", "run").agg(pl.col("TIME_FIRST").min().dt.epoch("us").alias("a"), pl.col("TIME_FIRST").max().dt.epoch("us").alias("b"))
    open_flows, hist = _peak_overlap(t0, t1), _peak_overlap(t0, t0 + look)
    pairs = _peak_overlap(p["a"].to_numpy(), p["b"].to_numpy() + look)
    state = {"block": COST_BLOCK, "tcp_flows": raw.height, "peak_open_flows": open_flows,
             "peak_flows_in_lookback": hist, "peak_pairs_in_lookback": pairs,
             # field sizes: V1 = 2x(packets 4 + bytes 8 + flags 1) + 2 times x 8; V2 = 10 packets x (length 2 + direction 1 + time 8);
             # V3 = per kept flow time 8 + bytes 8, per pair two IPv4 addresses 8
             "V1_state_MB": open_flows * 42 / 1e6, "V2_extra_state_MB": open_flows * 110 / 1e6,
             "V3_extra_state_MB": (hist * 16 + pairs * 8) / 1e6}
    (C.RESULTS / "rq2_state.json").write_text(json.dumps(state, indent=1))
    print(pl.DataFrame(rows), json.dumps(state, indent=1))


if __name__ == "__main__":
    {"check": check, "delay": delay, "evasion": evasion, "cost": cost}[sys.argv[1]]()
