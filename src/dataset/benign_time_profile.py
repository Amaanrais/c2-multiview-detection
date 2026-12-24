"""Stream benign.tar.gz once and count flows per minute, per file and protocol.

Output: data/interim/cc25/benign_minute_counts.csv with columns
file, minute (TIME_FIRST truncated to the minute), protocol, flows.
Evidence for decision D-08 (benign time range and block selection).
"""
import csv
import subprocess
import sys
from collections import Counter

from src import config as C

ARCHIVE = C.BENIGN_ARCHIVE
OUT = C.INTERIM_CC25 / "benign_minute_counts.csv"


def main() -> None:
    counts = Counter()
    current = None
    n = 0
    proc = subprocess.Popen(["tar", "-xOzf", str(ARCHIVE)], stdout=subprocess.PIPE, bufsize=1 << 24)
    for raw in proc.stdout:
        if raw.startswith(b"ipaddr SRC_IP"):          # header line = start of the next CSV in the archive
            current = "file1" if current is None else "file2"   # mapped to train/test afterwards by row count (Zenodo: train 132.7M, test 61.5M)
            print("header found -> assuming file:", current, "after", n, "lines", flush=True)
            continue
        parts = raw.split(b",", 6)
        try:
            key = (current, parts[5][:16].decode(), int(parts[4]))
        except (IndexError, ValueError, UnicodeDecodeError):   # e.g. macOS "._" resource files inside the archive
            counts[("unparsed", "", -1)] += 1
            continue
        counts[key] += 1
        n += 1
        if n % 10_000_000 == 0:
            print(f"{n:,} lines", flush=True)
    proc.wait()
    if proc.returncode != 0:
        sys.exit(f"tar exited with {proc.returncode}")

    with open(OUT, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["file", "minute", "protocol", "flows"])
        for (file, minute, proto), c in sorted(counts.items()):
            w.writerow([file, minute, proto, c])
    print("done:", f"{n:,}", "flows ->", OUT)


if __name__ == "__main__":
    main()
