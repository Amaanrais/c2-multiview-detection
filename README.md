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

> These findings come from the first pipeline (`notebooks/original_pipeline/c2_pipeline.ipynb`). It read some packet directions the wrong way round, so its V2 results are affected. The corrected v2 results are in [`docs/decision_log.md`](docs/decision_log.md) (D-17, D-18).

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

The project follows [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/). Where the template has one file per step, we have a folder of the same name.

```
c2-detection/
├── src/            <- all source code, one folder per pipeline step
│   ├── config.py            <- every path and setting
│   ├── dataset/             <- 1. raw data -> clean flows    (cc25.py, iot23.py)
│   ├── features/            <- 2. flows -> features          (build.py, one file per view: v1, v2, v3)
│   ├── modeling/            <- 3. train.py trains and saves models, predict.py uses saved models
│   └── evaluation/          <- 4. metrics, verdicts, bootstrap, external test (report.py, external_test.py)
├── data/                    <- git-ignored
│   ├── raw/                 <- original downloads, never changed (cc25/, iot23/)
│   ├── interim/             <- extracted and cleaned flows
│   └── processed/           <- feature tables the models read
├── models/                  <- git-ignored
│   ├── lightgbm/            <- trained models, named <views>__r<round>__s<seed>.txt
│   ├── predictions/         <- test scores of each model
│   └── archive/             <- superseded models, kept for comparison
├── notebooks/               <- exploration (00, 01) and the documented pipeline run (02)
│   └── original_pipeline/   <- the first pipeline, kept as a record
├── reports/
│   ├── results/             <- metrics per run and result tables
│   └── original_pipeline/   <- results of the first pipeline
├── references/              <- data dictionary and problem framing
├── docs/decision_log.md     <- every method decision and result
├── Makefile                 <- the commands below
└── pyproject.toml, uv.lock  <- dependencies, managed with uv
```

### Where do I look?

| I want to see... | File | Command |
|---|---|---|
| how raw data is cleaned | `src/dataset/cc25.py` | `make data` |
| how features are computed | `src/features/v1_flow_summary.py`, `v2_sequence.py`, `v3_multiflow.py` | `make features` |
| how models are trained | `src/modeling/train.py` | `make train` |
| how a saved model scores flows | `src/modeling/predict.py` | `uv run python -m src.modeling.predict --help` |
| how results are judged | `src/evaluation/report.py`, `judge.py` | `make evaluate` |
| how the IoT-23 test works | `src/evaluation/external_test.py` | `make external` |
| how delay, cost and evasion are measured | `src/evaluation/rq2.py` | `make rq2` |
| paths and settings | `src/config.py` | |
| why something was decided | `docs/decision_log.md` | |

## Setup (uv)

This project is managed with [uv](https://docs.astral.sh/uv/). Python version is pinned in `.python-version`.

```bash
uv sync                      # create .venv and install all dependencies (incl. dev group)
uv run jupyter lab           # open the notebooks locally
make help                    # list the pipeline commands
```

Add a dependency with `uv add <package>` (or `uv add --dev <package>` for tooling) so `pyproject.toml` and `uv.lock` stay in sync. Don't use `pip install` directly.

## How to run

**Google Colab (original workflow)**

1. Open `notebooks/original_pipeline/c2_pipeline.ipynb` in Google Colab (CPU is enough).
2. Run sections 1–6 to download the data and build the features (about 1 GB on Google Drive).
3. After a restart, run section 7 (reload) and continue from there.

Long cells save progress to Drive and resume after a disconnect.

**Locally**

Run `uv sync`, then open the notebook with `uv run jupyter lab`. Skip the `google.colab` Drive-mount cell and point the paths at `data/`. `notebooks/original_pipeline/cells.py` expects the intermediate parquet files (`features_v123.parquet`, `meta.parquet`, `fold.parquet`, `oof_scores.parquet`) in the working directory.

## Authors

Amar Kumar, Amaan Rais Shah
