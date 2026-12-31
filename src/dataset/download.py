"""Step 0: download the public datasets into data/raw/. Files that already exist are not downloaded again.

    python -m src.dataset.download cc25      # CESNET-CC25 IP flows, 15 GB; also unpacks the botnet flows
    python -m src.dataset.download iot23     # IoT-23 labels and six captures, 23 GB (external test only)
"""
from __future__ import annotations

import hashlib
import lzma
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

from src import config as C

CC25_URL = "https://zenodo.org/records/16753890/files"
CC25_MD5 = {"botnet.tar.gz": "4df0c80a20e6d6f74d91f406d7ca4b48", "benign.tar.gz": "f2e44c43391cefb1a36c780bf983563a"}

IOT23_URL = "https://mcfp.felk.cvut.cz/publicDatasets/IoT-23-Dataset"
IOT23_LABELS = "iot_23_datasets_small.tar.gz"
IOT23_PCAPS = {
    "34-1": "CTU-IoT-Malware-Capture-34-1/2018-12-21-15-50-14-192.168.1.195.pcap",
    "39-1": "CTU-IoT-Malware-Capture-39-1/2019-01-09-21-25-11-192.168.1.194.pcap",
    "43-1": "CTU-IoT-Malware-Capture-43-1/2019-01-10-19-22-51-192.168.1.198.pcap",
    "49-1": "CTU-IoT-Malware-Capture-49-1/2019-02-28-20-50-15-192.168.1.193.pcap",
    "honeypot-4-1": "CTU-Honeypot-Capture-4-1/2018-10-25-14-06-32-192.168.1.132.pcap.xz",
    "honeypot-5-1": "CTU-Honeypot-Capture-5-1/2018-09-21-capture.pcap",
}


def fetch(url: str, path: Path) -> None:
    """Download with curl to <path>.part, resuming a partial file, and rename it when complete."""
    if path.exists():
        print(f"{path.name}: already there")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    subprocess.run(["curl", "--fail", "--location", "--continue-at", "-", "--output", str(part), url], check=True)
    part.rename(path)


def check_md5(path: Path, expected: str) -> None:
    with open(path, "rb") as f:
        found = hashlib.file_digest(f, "md5").hexdigest()
    if found != expected:
        raise RuntimeError(f"{path}: MD5 is {found}, expected {expected}. Delete the file and download it again.")
    print(f"{path.name}: checksum ok")


def cc25() -> None:
    raw = C.BENIGN_ARCHIVE.parent
    for name, md5 in CC25_MD5.items():
        fetch(f"{CC25_URL}/{name}?download=1", raw / name)
        check_md5(raw / name, md5)
    if not C.BOTNET_DIR.exists():
        C.BOTNET_DIR.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(raw / "botnet.tar.gz") as tar:          # its top folder is botnet/
            tar.extractall(C.BOTNET_DIR.parent, filter="data")
    print("botnet flows ->", C.BOTNET_DIR.relative_to(C.ROOT))


def iot23() -> None:
    fetch(f"{IOT23_URL}/{IOT23_LABELS}", C.RAW_IOT23 / IOT23_LABELS)
    for cap, remote in IOT23_PCAPS.items():
        pcap = C.RAW_IOT23 / "pcap" / f"{cap}.pcap"
        if pcap.exists() or not remote.endswith(".xz"):
            fetch(f"{IOT23_URL}/IndividualScenarios/{remote}", pcap)
            continue
        packed = pcap.with_name(pcap.name + ".xz")
        fetch(f"{IOT23_URL}/IndividualScenarios/{remote}", packed)
        with lzma.open(packed) as src, open(pcap, "wb") as dst:
            shutil.copyfileobj(src, dst)


if __name__ == "__main__":
    {"cc25": cc25, "iot23": iot23}[sys.argv[1]]()
