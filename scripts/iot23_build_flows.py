"""IoT-23 PCAP -> CC25-format C2 flows -> pipeline v2 features, for the external test.

Exporter settings are the ones that reproduce all 160,745 published CC25 botnet flows (scripts/check_exporter_cc25.py).
Only packets of the labelled C2 endpoints are read: CC25's captures hold C2 traffic only, and IoT-23's scans would
otherwise fill ipfixprobe's flow cache and cut C2 flows short.

    python scripts/iot23_build_flows.py 34-1 [49-1 ...]     # needs data/iot23/pcap/<capture>.pcap and Docker
"""
import json
import subprocess
import sys

import polars as pl

from c2_detection import config as C
from c2_detection.data import fix_direction_token, keep_tcp, keep_two_sided, mark_botnet_warmup
from c2_detection.data.ipfix_text import read_ipfix_text
from c2_detection.features import build_features

IOT = C.ROOT / "data" / "iot23"
CACHE, PROCESS = "cache;active=300;inactive=30", "pstats"
CLIENT = r"192\.168\."                                  # the infected device is always 192.168.1.x


def export(cap: str, endpoints: list[tuple[str, int]]) -> None:
    bpf = " or ".join(f"(host {ip} and port {port})" for ip, port in endpoints)
    (IOT / "flows").mkdir(exist_ok=True)
    r = subprocess.run(["docker", "run", "--rm", "-v", f"{IOT}:/d", "ipfixprobe", "ipfixprobe",
                        "-i", f"pcap;file=/d/pcap/{cap}.pcap;filter={bpf}", "-s", CACHE, "-p", PROCESS,
                        "-o", f"text;m;file=/d/flows/{cap}.txt"], capture_output=True, text=True)
    log = r.stdout + r.stderr
    if r.returncode == 0:
        return
    # 49-1 and 39-1 are published with their last packet cut off. ipfixprobe then exits with an error after reading
    # everything before it. Accept only that case, and only if every packet read was also written.
    rows = [x.split() for x in log.splitlines() if x.split()[:1] == ["0"]]      # input row, output row
    if "truncated dump file" in log and len(rows) == 2 and rows[0][1] == rows[0][2] == rows[1][2]:
        print(f"{cap}: last packet of the PCAP is cut off; all {rows[0][1]} earlier C2 packets were used", file=sys.stderr)
        return
    raise RuntimeError(f"ipfixprobe failed on {cap}:\n{log}")


def build(cap: str) -> dict:
    ep = pl.read_csv(IOT / "inventory_c2.csv").filter(pl.col("capture") == cap)
    ends = [(ip, int(port)) for ip, port in ep.select("server", "port").iter_rows()]
    export(cap, ends)
    raw = read_ipfix_text(IOT / "flows" / f"{cap}.txt", client=CLIENT)
    keys = pl.DataFrame(ends, schema={"DST_IP": pl.String, "DST_PORT": pl.Int64}, orient="row")
    c2 = raw.join(keys, on=["DST_IP", "DST_PORT"], how="semi", maintain_order="left")
    df = c2.with_columns(pl.lit(cap).alias("capture"), pl.col("DST_IP").alias("c2_group"),
                         pl.lit(None, dtype=pl.String).alias("block"), pl.lit(-1).alias("fold"), pl.lit(1).alias("y"))
    df = mark_botnet_warmup(df, C.WARMUP)               # same order of steps as data/prepare.py
    df, _ = fix_direction_token(df)
    df = keep_two_sided(keep_tcp(df))
    feats, cols = build_features(df)
    assert cols == json.loads(C.FEATURE_COLUMNS.read_text()), "feature columns differ from training"
    feats.write_parquet(IOT / f"features_{cap}.parquet")
    df.write_parquet(IOT / f"flows_{cap}.parquet")
    return {"capture": cap, "flows_from_pcap": raw.height, "c2_endpoint_flows": c2.height, "packets": int((c2["PACKETS"] + c2["PACKETS_REV"]).sum()),
            "two_sided": df.height, "test_flows": feats.height, "zeek_flows": int(ep["flows"].sum()), "zeek_two_sided": int(ep["usable"].sum())}


if __name__ == "__main__":
    for cap in sys.argv[1:]:
        print(json.dumps(build(cap), indent=1))
