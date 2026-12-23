"""Count usable C2 and benign flows per capture and C2 server in IoT-23, streaming the label archive
(data/iot_23_datasets_small.tar.gz, about 47 GB of Zeek conn.log.labeled text) without unpacking it.

Usable = what pipeline v2 would keep: TCP (D-05) and two-sided (D-11). Zeek flows approximate the ipfixprobe
flows used for CESNET-CC25, so these counts are estimates.

    python scripts/iot23_c2_inventory.py            # writes data/iot23/inventory_{c2,benign,labels}.csv
"""
import io
import subprocess
import tarfile
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data" / "iot_23_datasets_small.tar.gz"
OUT = ROOT / "data" / "iot23"
CHUNK = 1 << 27
# Zeek column positions; everything from column 20 on is tunnel_parents + labels, separated by tabs in some
# captures and by spaces in others, so it is joined into one string.
COLS = {0: "ts", 4: "server", 5: "port", 6: "proto", 9: "orig_bytes", 10: "resp_bytes", 11: "state", 18: "resp_pkts"}


def parse(buf: bytes, n_cols: int) -> pl.DataFrame:
    df = pl.read_csv(io.BytesIO(buf), separator="\t", has_header=False, quote_char=None, comment_prefix="#",
                     schema={f"c{i}": pl.String for i in range(n_cols)})
    return df.select(*[pl.col(f"c{i}").alias(n) for i, n in COLS.items()],
                     pl.concat_str([pl.col(f"c{i}").fill_null("") for i in range(20, n_cols)], separator=" ")
                       .str.replace_all(r"\s+", " ").alias("label")).with_columns(
        pl.col("ts").cast(pl.Float64),
        *[pl.col(c).cast(pl.Int64, strict=False).fill_null(0) for c in ("resp_pkts", "orig_bytes", "resp_bytes")],
    ).with_columns(usable=(pl.col("proto") == "tcp") & (pl.col("resp_pkts") > 0),
                   c2=pl.col("label").str.contains("C&C", literal=True),
                   # benign = labelled benign, or no label at all (the 34-1 convention)
                   benign=pl.col("label").str.contains("(?i)benign") | ~pl.col("label").str.contains("[A-Za-z]{3}")
                          | (pl.col("label").str.strip_chars(" -") == "(empty)"))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    c2, ben, labels = [], [], []
    gz = subprocess.Popen(["gzip", "-dc", str(ARCHIVE)], stdout=subprocess.PIPE, bufsize=1 << 22)
    with tarfile.open(fileobj=gz.stdout, mode="r|", bufsize=1 << 22) as tar:
        for m in tar:
            if not m.name.endswith("conn.log.labeled"):
                continue
            cap = m.name.split("IoTScenarios/")[1].split("/")[0].replace("CTU-IoT-Malware-Capture-", "")
            f, rest, n_cols, rows = tar.extractfile(m), b"", None, 0
            while True:
                block = f.read(CHUNK)
                buf = rest + block
                if not buf:
                    break
                cut = len(buf) if not block else buf.rfind(b"\n") + 1
                buf, rest = buf[:cut], buf[cut:]
                if not buf:
                    continue
                if n_cols is None:
                    n_cols = next(l for l in buf.split(b"\n", 50) if l and not l.startswith(b"#")).count(b"\t") + 1
                d = parse(buf, n_cols).with_columns(capture=pl.lit(cap))
                rows += d.height
                labels.append(d.group_by("capture", "label").len())
                c2.append(d.filter("c2"))
                ben.append(d.filter(pl.col("benign") & ~pl.col("c2")).group_by("capture", "server", "port")
                            .agg(flows=pl.len(), usable=pl.col("usable").sum()))
            print(f"{cap}: {rows:,} flows", flush=True)
    if gz.wait() not in (0, -13):
        raise RuntimeError("gzip failed")

    c2 = pl.concat(c2)
    t = (c2.group_by("capture", "server", "port").agg(
            flows=pl.len(), usable=pl.col("usable").sum(),
            with_data=(pl.col("usable") & (pl.col("orig_bytes") + pl.col("resp_bytes") > 0)).sum(),
            hours=((pl.col("ts").max() - pl.col("ts").min()) / 3600).round(1),
            median_gap_s=pl.col("ts").sort().diff().median().round(1),
            labels=pl.col("label").str.extract(r"(C&C[\w-]*)").unique().sort().str.join(","))
           .sort("usable", "flows", descending=True))
    b = pl.concat(ben).group_by("capture", "server", "port").agg(pl.col("flows", "usable").sum())
    known = c2.select("capture", "server").unique().with_columns(is_c2=pl.lit(True))
    b = b.join(known, on=["capture", "server"], how="left").with_columns(pl.col("is_c2").fill_null(False))
    lab = pl.concat(labels).group_by("capture", "label").agg(pl.col("len").sum()).sort("capture", "len", descending=[False, True])
    t.write_csv(OUT / "inventory_c2.csv"); b.write_csv(OUT / "inventory_benign.csv"); lab.write_csv(OUT / "inventory_labels.csv")


if __name__ == "__main__":
    main()
