"""Feature views. Add a view by adding a module with NAME, NEEDS_HISTORY and build(flows),
then listing it in VIEWS. Feature sets are chosen by view name, never by column position.
"""
from __future__ import annotations

import polars as pl

from c2_detection.features import v1_flow_summary, v2_sequence, v3_multiflow

VIEWS = {m.NAME: m for m in (v1_flow_summary, v2_sequence, v3_multiflow)}
META = ["y", "fold", "capture", "c2_group", "block"]


def build_features(flows: pl.DataFrame, views: list[str] | None = None) -> tuple[pl.DataFrame, dict[str, list[str]]]:
    """Compute the requested views and return evaluation rows only, plus {view: [columns]}.

    Views with NEEDS_HISTORY (V3) are computed on all flows so warm-up flows serve as history,
    then warm-up rows are dropped (D-08). Other views are computed on evaluation rows only."""
    views = views or list(VIEWS)
    keep = ~flows["warmup"]
    ev = flows.filter(keep)
    parts, columns = [ev.select(META)], {}
    for v in views:
        mod = VIEWS[v]
        f = mod.build(flows).filter(keep) if getattr(mod, "NEEDS_HISTORY", False) else mod.build(ev)
        f = f.cast(pl.Float32)
        columns[v] = f.columns
        parts.append(f)
    return pl.concat(parts, how="horizontal"), columns


def feature_set(columns: dict[str, list[str]], views: list[str]) -> list[str]:
    """e.g. feature_set(cols, ["V1", "V3"]) -> V1 columns + V3 columns."""
    return [c for v in views for c in columns[v]]
