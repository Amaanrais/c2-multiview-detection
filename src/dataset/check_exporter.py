"""Compare flows rebuilt from CC25's botnet PCAPs with the published CC25 flows, field by field.

    python -m src.dataset.check_exporter <dir with <capture>__<pcap>.txt files>
"""
import sys
from pathlib import Path

import polars as pl

from src import config as C
from src.dataset.ipfix_text import read_ipfix_text
from src.dataset.filters import fix_direction_token
from src.dataset.loading import load_botnet


def main() -> None:
    pub, _ = fix_direction_token(load_botnet(C.BOTNET_DIR))   # D-17
    new = pl.concat([read_ipfix_text(f, client=r"10\.").with_columns(pl.lit(f.name.split("__")[0]).alias("capture"))
                     for f in sorted(Path(sys.argv[1]).glob("*.txt")) if f.stem[-5:] in ("train", "-test", "_test")])
    KEY = ["capture", "SRC_IP", "SRC_PORT", "DST_IP", "DST_PORT", "PROTOCOL", "TIME_FIRST"]
    fields = [c for c in pub.columns if c not in KEY]
    print(f"published {pub.height:,} | rebuilt {new.height:,} | duplicate keys {pub.height - pub.unique(KEY).height}, "
          f"{new.height - new.unique(KEY).height}")
    j = pub.join(new.select(KEY + fields), on=KEY, how="full", suffix="_new", coalesce=True)
    both = j.filter(pl.col("PACKETS").is_not_null() & pl.col("PACKETS_new").is_not_null())
    print(f"same key in both: {both.height:,} | only published {j['PACKETS_new'].null_count():,} | only rebuilt {j['PACKETS'].null_count():,}")
    for f in fields:
        print(f"  {f:20s} equal in {(both[f] == both[f + '_new']).mean():.5%}")
    exact = both.filter(pl.all_horizontal([pl.col(f) == pl.col(f + "_new") for f in fields]))
    print(f"all fields equal: {exact.height:,} ({exact.height / pub.height:.3%} of published)")
    bad = j.filter(pl.any_horizontal([pl.col(f).ne_missing(pl.col(f + "_new")) for f in fields]))
    print(bad.group_by("capture").len().sort("len", descending=True).head(12))
    print(bad.select(KEY[1:] + ["TIME_LAST", "TIME_LAST_new", "PACKETS", "PACKETS_new", "PPI_PKT_LENGTHS", "PPI_PKT_LENGTHS_new"]).head(6).to_dicts())


if __name__ == "__main__":
    main()
