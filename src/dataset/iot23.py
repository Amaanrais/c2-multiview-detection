"""IoT-23 PCAP -> CC25-format flow tables, for the external test (D-19).

Exporter settings are the ones that reproduce all 160,745 published CC25 botnet flows (dataset/check_exporter.py).
Only packets of the labelled C2 endpoints are read: CC25's captures hold C2 traffic only, and IoT-23's scans would
otherwise fill ipfixprobe's flow cache and cut C2 flows short.

Normal-device captures (names starting with "honeypot-") have no C2: all their TCP flows are kept, labelled benign.

    python -m src.dataset.iot23 34-1 [49-1 honeypot-4-1 ...]     # needs data/raw/iot23/pcap/<capture>.pcap and Docker
"""
import json
import subprocess
import sys

import polars as pl

from src import config as C
from src.dataset import fix_direction_token, keep_tcp, keep_two_sided, mark_botnet_warmup, orient_client_to_server
from src.dataset.ipfix_text import read_ipfix_text

CACHE, PROCESS = "cache;active=300;inactive=30", "pstats"
CLIENT = r"192\.168\."                                  # the infected device is always 192.168.1.x


def export(cap: str, endpoints: list[tuple[str, int]]) -> None:
    bpf = " or ".join(f"(host {ip} and port {port})" for ip, port in endpoints) or "tcp"
    out = C.INTERIM_IOT23 / "flows"
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run(["docker", "run", "--rm", "-v", f"{C.RAW_IOT23 / 'pcap'}:/pcap:ro", "-v", f"{out}:/out", "ipfixprobe", "ipfixprobe",
                        "-i", f"pcap;file=/pcap/{cap}.pcap;filter={bpf}", "-s", CACHE, "-p", PROCESS,
                        "-o", f"text;m;file=/out/{cap}.txt"], capture_output=True, text=True)
    log = r.stdout + r.stderr
    if r.returncode == 0:
        return
    # 49-1 and 39-1 are published with their last packet cut off. ipfixprobe then exits with an error after reading
    # everything before it. Accept only that case, and only if every packet read was also written.
    rows = [x.split() for x in log.splitlines() if x.split()[:1] == ["0"]]      # input row, output row
    if "truncated dump file" in log and len(rows) == 2 and rows[0][1] == rows[0][2] == rows[1][2]:
        print(f"{cap}: last packet of the PCAP is cut off; all {rows[0][1]} earlier packets were used", file=sys.stderr)
        return
    raise RuntimeError(f"ipfixprobe failed on {cap}:\n{log}")


def build(cap: str) -> dict:
    ep = pl.read_csv(C.INTERIM_IOT23 / "inventory_c2.csv").filter(pl.col("capture") == cap)
    ends = [(ip, int(port)) for ip, port in ep.select("server", "port").iter_rows()]
    export(cap, ends)
    raw = read_ipfix_text(C.INTERIM_IOT23 / "flows" / f"{cap}.txt", client=CLIENT)
    benign = cap.startswith("honeypot-")
    keys = pl.DataFrame(ends, schema={"DST_IP": pl.String, "DST_PORT": pl.Int64}, orient="row")
    c2 = raw if benign else raw.join(keys, on=["DST_IP", "DST_PORT"], how="semi", maintain_order="left")
    df = c2.with_columns(pl.lit(cap).alias("capture"), (pl.lit(None, dtype=pl.String) if benign else pl.col("DST_IP")).alias("c2_group"),
                         pl.lit(None, dtype=pl.String).alias("block"), pl.lit(-1).alias("fold"), pl.lit(int(not benign)).alias("y"))
    df = mark_botnet_warmup(df, C.WARMUP)               # same order of steps as dataset/cc25.py
    df, _ = fix_direction_token(df)
    df, flipped = orient_client_to_server(keep_two_sided(keep_tcp(df)))
    df.write_parquet(C.INTERIM_IOT23 / f"flows_{cap}.parquet")
    return {"capture": cap, "flows_from_pcap": raw.height, "kept_endpoint_flows": c2.height, "flipped (D-11)": flipped, "packets": int((c2["PACKETS"] + c2["PACKETS_REV"]).sum()),
            "two_sided": df.height, "test_flows": int((~df["warmup"]).sum()), "zeek_flows": int(ep["flows"].sum()), "zeek_two_sided": int(ep["usable"].sum())}


if __name__ == "__main__":
    for cap in sys.argv[1:]:
        print(json.dumps(build(cap), indent=1))
