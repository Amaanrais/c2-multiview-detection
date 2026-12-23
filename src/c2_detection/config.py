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
FEATURES = OUT / "features.parquet"                    # stage 2 output
FEATURE_COLUMNS = OUT / "feature_columns.json"

# ---- stage 3: models (D-09, D-12, D-06)
RESULTS = ROOT / "results" / "v2"                        # per-run metrics (small, tracked)
SCORES = OUT / "scores"                                  # botnet test scores per run (large, not tracked)
MODELS = OUT / "models"                                  # one LightGBM text file per run (large, not tracked)
TARGET_FPRS = [0.01, 0.001, 0.0001]                      # D-09
MAIN_FPR = 0.001                                         # D-12 point 1

# D-12 point 3: one fixed LightGBM configuration for every feature set, no tuning.
# n_estimators / learning_rate / num_leaves are inherited from scripts/cells.py.
# Row and column subsampling are added so the seed changes the model: with the inherited settings
# alone, seeds 0 and 1 gave predictions differing by at most 9e-5 (330k-flow sample, 2026-12-18),
# which makes D-12's seed-SD rule (point 4.3) degenerate. Accepted as D-14.
# bagging_freq=1 is required: with the default 0, LightGBM silently ignores bagging_fraction.
LGBM_PARAMS = dict(
    objective="binary", learning_rate=0.05, num_leaves=63, num_iterations=300,
    bagging_fraction=0.8, bagging_freq=1, feature_fraction=0.8,
    num_threads=0, verbose=-1, deterministic=True, force_row_wise=True,
)

# Malware family per capture, copied from notebooks/c2_pipeline.ipynb (per-family recall, D-10 family mix).
FAMILY = {
    "1-u4": "Gafgyt", "2-u5": "Mirai", "3-u6": "Mirai", "4-u7": "Mirai", "5-u8": "Mirai", "6-u8_2": "Kaiji",
    "7-u6_3": "Mirai", "8-u8_3": "Mirai", "9-u0_0": "Miori", "10-u5_4": "Hailbot", "11-u6_4": "Gafgyt",
    "12-u7_4": "Mirai", "13-u8_4": "Hailbot", "14-u9": "Hailbot", "15-u10": "Mirai", "16-u11": "Gafgyt",
    "17-u10_3": "Hailbot", "18-u11_2": "Mirai", "19-u11_3": "Mirai", "20-u9_4": "Gafgyt", "21-u10_4": "Mirai",
    "22-u11_5": "Gafgyt", "23-u12_5": "Gafgyt", "24-u12_6": "Mirai", "25-u9_7": "Xorbot", "26-u10_7": "Gafgyt",
    "27-u12_7": "Hailbot", "28-u9_8": "Gafgyt", "29-u10_8": "Mirai", "30-u11_8": "Gafgyt", "31-u9_9": "Gafgyt",
    "32-u12_9": "Mirai",
}
