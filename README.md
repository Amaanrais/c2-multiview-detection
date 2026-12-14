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
- Malformed `--1` direction tokens (botnet only) normalised
- Same 15-minute timing window for both classes
- Thresholds set on benign scores at fixed FPRs (1%, 0.1%, 0.01%)

## Files

| File | Contents |
|---|---|
| `c2_pipeline.ipynb` | Full pipeline, in run order, with outputs |
| `cells.py` | Feature extraction and RQ2 cells as a plain script |
| `rq1_seeds.csv` | Main results, 3 seeds × 5 folds |
| `percap_seeds.csv`, `percap_median.csv` | Recall per botnet capture |
| `lofo_seeds.csv` | Unseen-family results, 3 seeds |
| `rf_summary.csv` | Random Forest check |
| `rq2_*.csv` | Latency, extraction cost and evasion (padding, jitter) |
| `results_rq1.csv`, `per_capture_recall.csv`, `lofo_results.csv` | Initial single run (superseded) |

## How to run

1. Open `c2_pipeline.ipynb` in Google Colab (CPU is enough).
2. Run sections 1–6 to download the data and build the features (about 1 GB on Google Drive).
3. After a restart, run section 7 (reload) and continue from there.

Long cells save progress to Drive and resume after a disconnect.

## Authors

Amar Kumar, Amaan Rais Shah
