# Do More Views Help? Multi-View Botnet C2 Detection

Code and results for a leakage-controlled study of which passive traffic views help detect botnet command-and-control (C2) traffic. Paper in preparation for **CIIT 2027**.

## What we test

We compare three views of the same network flows, all without payloads, IPs or ports:

| View | What it sees | Features |
|---|---|---|
| **V1** Flow summary | packets, bytes, duration, TCP flags | 13 |
| **V2** Packet sequence | sizes, directions and timing of the first 10 payload packets | 24 |
| **V3** Multi-flow timing | how often the same host pair reconnects (15-minute look-back) | 7 |

Models: LightGBM (3 seeds) and a Random Forest check.

## Key findings

> These findings come from the first pipeline (`notebooks/c2_pipeline.ipynb`). It read some packet directions the wrong way round, so its V2 results are affected. The corrected v2 results are in [`docs/decision_log.md`](docs/decision_log.md) (D-17, D-18).

- ROC-AUC is near-perfect for every view (0.997–0.999), so it can't tell them apart.
- At strict false-positive rates, **timing (V3) helps**: recall at 0.01% FPR rises from 0.77 to 0.91.
- **Packet sequences (V2) hurt on average** and make results unstable across seeds.
- Which view rescues an **unseen family** depends on the family (Gafgyt: V2 or V3; Mirai: V3 only; Xorbot: all views).
- One family (**Kaiji**) is missed by every view.

## Data

[CESNET-CC25](https://zenodo.org/records/16753890): 32 botnet captures plus a contiguous 2-million-flow benign block (about 18.6 minutes). The data is **not included**; the notebook downloads it.

## Evaluation controls

- Folds disjoint by **C2 server**, not just by capture
- No IP or port features, no fitted preprocessing
- Direction token `--1` (botnet only) read as `+1` in pipeline v2, checked against the raw PCAPs (D-17)
- Same 15-minute timing window for both classes
- Thresholds set on benign scores at fixed FPRs (1%, 0.1%, 0.01%)

## Repository layout

```
c2-detection/
├── notebooks/
│   ├── c2_pipeline.ipynb               # Full multi-view pipeline, in run order, with outputs (Colab)
│   └── 01_eda_periodic_multiflow.ipynb # EDA of the periodic multi-flow dataset
├── scripts/
│   └── cells.py                        # Feature extraction and RQ2 cells as a plain script
├── results/
│   ├── rq1_seeds.csv                   # Main results, 3 seeds × 5 folds
│   ├── percap_seeds.csv                # Recall per botnet capture (per seed)
│   ├── percap_median.csv               # Recall per botnet capture (median)
│   ├── lofo_seeds.csv                  # Unseen-family (leave-one-family-out) results, 3 seeds
│   ├── rf_summary.csv                  # Random Forest check
│   ├── rq2_*.csv                       # Latency, extraction cost and evasion (padding, jitter)
│   └── initial_run/                    # Initial single run (superseded)
├── src/c2_detection/                   # Reusable Python package (uv project)
├── docs/                               # Problem framing and data dictionary
├── data/                               # Local datasets — git-ignored, never committed
├── pyproject.toml / uv.lock            # Dependencies, managed with uv
└── README.md
```

## Setup (uv)

This project is managed with [uv](https://docs.astral.sh/uv/). Python version is pinned in `.python-version`.

```bash
uv sync                      # create .venv and install all dependencies (incl. dev group)
uv run jupyter lab           # open the notebooks locally
uv run python scripts/cells.py
```

Add a dependency with `uv add <package>` (or `uv add --dev <package>` for tooling) so `pyproject.toml` and `uv.lock` stay in sync. Don't use `pip install` directly.

## How to run

**Google Colab (original workflow)**

1. Open `notebooks/c2_pipeline.ipynb` in Google Colab (CPU is enough).
2. Run sections 1–6 to download the data and build the features (about 1 GB on Google Drive).
3. After a restart, run section 7 (reload) and continue from there.

Long cells save progress to Drive and resume after a disconnect.

**Locally**

Run `uv sync`, then open the notebook with `uv run jupyter lab`. Skip the `google.colab` Drive-mount cell and point the paths at `data/`. `scripts/cells.py` expects the intermediate parquet files (`features_v123.parquet`, `meta.parquet`, `fold.parquet`, `oof_scores.parquet`) in the working directory.

## Authors

Amar Kumar, Amaan Rais Shah
