"""Pipeline v2 configuration. Every value points to the decision-log entry that fixes it."""
from datetime import datetime, timedelta
from pathlib import Path

from c2_detection.data.blocks import Block

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "ip-flow-data"
BENIGN_ARCHIVE = DATA / "benign.tar.gz"
BOTNET_DIR = DATA / "extracted" / "botnet"
BLOCK_DIR = DATA / "extracted" / "benign_blocks"        # D-08 extracted blocks
OUT = ROOT / "data" / "v2"                               # prepared tables

N_FOLDS = 5                                              # D-10
WARMUP = timedelta(minutes=15)                           # D-08: = V3 look-back
EVAL = timedelta(minutes=10)                             # D-08 start was 5; raised to 10 because 2 folds had < 500k benign (D-11)
EXTRACT_WINDOW = WARMUP + timedelta(minutes=10)          # extract 10 eval minutes so EVAL can grow without re-reading the archive
SEEDS = [0, 1, 2, 3, 4]                                  # D-12


def validation_fold(k: int) -> int:                      # D-09
    return (k + 1) % N_FOLDS


# D-08 / D-10: 10 blocks spread over the usable range 07:39-23:56 (both benign files pooled),
# 2 per fold, each fold pairing two different times of day.
# Strata: morning 07:39-12:00, afternoon 12:00-17:19, evening 17:26-23:56.
_day = datetime(2025, 3, 5)
_t = lambda h, m: _day.replace(hour=h, minute=m)
BLOCKS = [
    Block("b0745_morning",   _t(7, 45),  0), Block("b1745_evening",   _t(17, 45), 0),
    Block("b0925_morning",   _t(9, 25),  1), Block("b1925_evening",   _t(19, 25), 1),
    Block("b1105_morning",   _t(11, 5),  2), Block("b1425_afternoon", _t(14, 25), 2),
    Block("b1245_afternoon", _t(12, 45), 3), Block("b2105_evening",   _t(21, 5),  3),
    Block("b1605_afternoon", _t(16, 5),  4), Block("b2245_evening",   _t(22, 45), 4),
]
