"""External test of the saved CC25 models on IoT-23, by the rules of D-19. Nothing is trained or tuned here.

    python -m src.evaluation.external_test        # writes reports/results/external_iot23.csv
"""
from __future__ import annotations

import polars as pl

from src import config as C
from src.modeling.predict import predict

SETS = ["V1", "V1+V2", "V1+V3", "V1+V2+V3"]
OUT_CSV = C.RESULTS / "external_iot23.csv"


def score_all(parts: dict[str, pl.DataFrame]) -> pl.DataFrame:
    """One row per model x part x capture x group: number of flows and share flagged."""
    out = []
    for part, feats in parts.items():
        group = feats.select("capture", pl.coalesce("c2_group", "block", "capture").alias("group"))
        for exp in SETS:
            for k in range(C.N_FOLDS):
                for s in C.SEEDS:
                    g = (group.with_columns(pl.Series("hit", predict(feats, exp, k, s)[1]))
                              .group_by("capture", "group").agg(pl.len().alias("n"), pl.col("hit").mean().alias("flagged")))
                    out.append(g.select(pl.lit(part).alias("part"), pl.lit(exp).alias("experiment"),
                                        pl.lit(k).alias("round"), pl.lit(s).alias("seed"), pl.all()))
    return pl.concat(out).sort("part", "experiment", "round", "seed", "capture", "group")


def main_metric(res: pl.DataFrame) -> pl.DataFrame:
    """D-19 point 4: servers -> captures -> 4 captures, per model."""
    return (res.filter(pl.col("part") == "c2")
               .group_by("experiment", "round", "seed", "capture").agg(pl.col("flagged").mean())
               .group_by("experiment", "round", "seed").agg(pl.col("flagged").mean().alias("recall")))


def main() -> None:
    read = lambda caps: pl.concat([pl.read_parquet(C.PROCESSED_IOT23 / f"features_{c}.parquet") for c in caps])
    res = score_all({"c2": read(C.IOT23_C2_CAPTURES), "device": read(C.IOT23_DEVICES), "cc25_benign": pl.read_parquet(C.EXTERNAL_BENIGN_FEATURES)})
    res.write_csv(OUT_CSV)
    print(main_metric(res).group_by("experiment").agg(pl.col("recall").mean(), pl.len()))


if __name__ == "__main__":
    main()
