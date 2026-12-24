"""Read the text output of ipfixprobe (`-o "text;m"`, `-p pstats`) into the CESNET-CC25 flow schema.

ipfixprobe reports a flow from the sender of its first packet. CC25's botnet CSVs always list the lab machine as
source, so flows are flipped to `client` (the monitored machine) when it is given.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import polars as pl

_FLOW = re.compile(r"^\s*(\d+)@(\S+):(\d+)->(\S+):(\d+) (\d+)->(\d+) (\d+)->(\d+) (\d+)->(\d+) (\S+?)->(\S+)(.*)$")
_EXT = {k: re.compile(rf"\b{k}=\(([^)]*)\)") for k in ("ppisizes", "ppitimes", "ppiflags", "ppidirs")}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _time(s: str) -> str:
    # "<seconds>.<microseconds>" with the microseconds NOT zero-padded: "7.429" is 7 s + 429 us
    sec, _, us = s.partition(".")
    t = _EPOCH + timedelta(seconds=int(sec), microseconds=int(us or 0))
    return t.strftime("%Y-%m-%dT%H:%M:%S.%f")


def read_ipfix_text(path: str | Path, client: str | None = None) -> pl.DataFrame:
    """`client`: regex matched against the start of an address; a flow whose destination matches is flipped."""
    is_client = re.compile(client).match if client else (lambda _: False)
    rows = []
    for line in Path(path).read_text(encoding="latin-1").splitlines()[1:]:
        m = _FLOW.match(line)
        if m is None:
            if re.match(r"^\s*\d+@", line) and "[" not in line:
                raise ValueError(f"{path}: cannot parse {line[:120]!r}")
            continue                                   # IPv6 and statistics lines
        pr, a, ap, b, bp, p1, p2, b1, b2, f1, f2, t1, t2, rest = m.groups()
        ext = {k: (x.group(1).split(",") if (x := r.search(rest)) and x.group(1) else []) for k, r in _EXT.items()}
        dirs = ext["ppidirs"]
        if is_client(b) and not is_client(a):
            a, ap, b, bp, p1, p2, b1, b2, f1, f2 = b, bp, a, ap, p2, p1, b2, b1, f2, f1
            dirs = ["-1" if d == "1" else "1" for d in dirs]
        rows.append((a, int(ap), b, int(bp), int(pr), t1, t2, int(p1), int(p2), int(b1), int(b2), int(f1), int(f2),
                     "[" + "|".join(map(_time, ext["ppitimes"])) + "]", "[" + "|".join(ext["ppisizes"]) + "]",
                     "[" + "|".join(dirs) + "]", "[" + "|".join(ext["ppiflags"]) + "]"))
    cols = ["SRC_IP", "SRC_PORT", "DST_IP", "DST_PORT", "PROTOCOL", "TIME_FIRST", "TIME_LAST", "PACKETS", "PACKETS_REV",
            "BYTES", "BYTES_REV", "TCP_FLAGS", "TCP_FLAGS_REV", "PPI_PKT_TIMES", "PPI_PKT_LENGTHS",
            "PPI_PKT_DIRECTIONS", "PPI_PKT_FLAGS"]
    types = {c: (pl.Int64 if c in ("SRC_PORT", "DST_PORT", "PROTOCOL", "PACKETS", "PACKETS_REV", "BYTES", "BYTES_REV",
                                   "TCP_FLAGS", "TCP_FLAGS_REV") else pl.String) for c in cols}
    return pl.DataFrame(rows, schema=types, orient="row").with_columns(
        pl.col("TIME_FIRST", "TIME_LAST").str.to_datetime(time_unit="us"))
