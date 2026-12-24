"""Step 2: flow tables -> feature tables. The views themselves are in v1_flow_summary, v2_sequence, v3_multiflow.

    python -m src.features.build cc25        # training data    -> data/processed/cc25/features.parquet
    python -m src.features.build external    # D-19 test data   -> data/processed/{iot23,cc25}/
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import polars as pl

from src import config as C
from src.features import build_features


def build_cc25() -> None:
    feats, cols = build_features(pl.read_parquet(C.FLOWS))
    C.PROCESSED_CC25.mkdir(parents=True, exist_ok=True)
    feats.write_parquet(C.FEATURES)
    C.FEATURE_COLUMNS.write_text(json.dumps(cols, indent=1))
    print(feats.shape, "->", C.FEATURES)


def build_for_saved_models(flows: pl.DataFrame, path: Path) -> None:
    """Test data for models that already exist: the columns must be exactly the training columns."""
    feats, cols = build_features(flows)
    if cols != json.loads(C.FEATURE_COLUMNS.read_text()):
        raise RuntimeError("feature columns differ from training")
    path.parent.mkdir(parents=True, exist_ok=True)
    feats.write_parquet(path)
    print(feats.shape, "->", path)


def build_external() -> None:
    from src.dataset.cc25 import build_external_benign
    for cap in C.IOT23_C2_CAPTURES + C.IOT23_DEVICES:
        build_for_saved_models(pl.read_parquet(C.INTERIM_IOT23 / f"flows_{cap}.parquet"),
                               C.PROCESSED_IOT23 / f"features_{cap}.parquet")
    build_for_saved_models(build_external_benign(), C.EXTERNAL_BENIGN_FEATURES)


if __name__ == "__main__":
    {"cc25": build_cc25, "external": build_external}[sys.argv[1]]()
