"""Benign time blocks with a warm-up period (D-08) and the botnet warm-up rule."""
from __future__ import annotations

import csv
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import polars as pl

from c2_detection.data.loading import read_flows


@dataclass(frozen=True)
class Block:
    name: str
    start: datetime           # warm-up starts here
    fold: int


def extract_benign_blocks(archive: Path, blocks: list[Block], out_dir: Path,
                          window: timedelta) -> dict:
    """One streaming pass over benign.tar.gz. For each block, keep TCP flows whose TIME_FIRST lies in
    [start, start + window) and write them to <out_dir>/<name>.parquet. Both benign files are pooled
    (D-08). Two-sided filtering is NOT done here, so one-sided shares can be reported per block.
    Idempotent: skips the work if every block file and stats.json already exist."""
    out_dir.mkdir(parents=True, exist_ok=True)
    stats_path = out_dir / "stats.json"
    if stats_path.exists() and all((out_dir / f"{b.name}.parquet").exists() for b in blocks):
        return json.loads(stats_path.read_text())

    fmt = "%Y-%m-%dT%H:%M:%S"
    bounds = [(b.start.strftime(fmt), (b.start + window).strftime(fmt), b) for b in blocks]
    writers, handles, header = {}, {}, None
    stats = {b.name: {"tcp_flows": 0} for b in blocks}
    proc = subprocess.Popen(["tar", "-xOzf", str(archive)], stdout=subprocess.PIPE, bufsize=1 << 24)
    assert proc.stdout is not None
    for raw in proc.stdout:
        if raw.startswith(b"ipaddr SRC_IP"):
            header = raw.decode().rstrip("\n").split(",")
            continue
        parts = raw.split(b",", 6)
        if len(parts) < 7 or parts[4] != b"6":
            continue
        t = parts[5][:19].decode(errors="replace")
        for lo, hi, b in bounds:
            if lo <= t < hi:
                if b.name not in writers:
                    tmp = out_dir / f"{b.name}.csv"
                    handles[b.name] = open(tmp, "w", newline="")
                    writers[b.name] = csv.writer(handles[b.name])
                    writers[b.name].writerow(header)
                handles[b.name].write(raw.decode(errors="replace"))
                stats[b.name]["tcp_flows"] += 1
                break
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"tar exited with {proc.returncode}")
    for h in handles.values():
        h.close()
    for b in blocks:
        tmp = out_dir / f"{b.name}.csv"
        read_flows(tmp).write_parquet(out_dir / f"{b.name}.parquet")
        tmp.unlink()
    stats_path.write_text(json.dumps(stats, indent=1))
    return stats


def load_benign_blocks(blocks: list[Block], out_dir: Path, warmup: timedelta,
                       evaluation: timedelta) -> pl.DataFrame:
    """Read the extracted blocks and mark each flow as warm-up (V3 history only) or eval."""
    parts = []
    for b in blocks:
        df = pl.read_parquet(out_dir / f"{b.name}.parquet")
        eval_start, eval_end = b.start + warmup, b.start + warmup + evaluation
        df = (df.filter(pl.col("TIME_FIRST") < eval_end)          # flows after the eval window are not needed
                .with_columns(pl.lit(b.name).alias("block"), pl.lit(b.fold, dtype=pl.Int64).alias("fold"),
                              (pl.col("TIME_FIRST") < eval_start).alias("warmup")))
        parts.append(df)
    return pl.concat(parts)


def mark_botnet_warmup(bot: pl.DataFrame, warmup: timedelta) -> pl.DataFrame:
    """D-08: the first `warmup` of each capture builds V3 history only. Capture start = first flow."""
    start = pl.col("TIME_FIRST").min().over("capture")
    return bot.with_columns((pl.col("TIME_FIRST") < start + warmup).alias("warmup"))
