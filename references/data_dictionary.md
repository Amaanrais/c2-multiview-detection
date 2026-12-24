# Data Dictionary — CESNET-CC25 Periodic Multiflow Dataset

**Source:** CESNET-CC25 Periodic Multiflow Time-Series Features (`zenodo.16753981`, Oškera et al., 2025)  
**Extraction Pipeline:** `EnhancedDeCrypto` (Lomb–Scargle periodicity filter + statistical/spectral feature distillation)  
**Working Slice (Phase 1):** Window $t = 1800\text{s}$ (30 min), minimum 10 netflows per dependency/time series  
**Status:** Starter dictionary — **validated column names & types**; exact ranges, null/inf counts, and `*_value` / `difftimes_*` semantics to be finalized after running `notebooks/01_eda_periodic_multiflow.ipynb`.

---

## 1. Archive & Split Summary (`WINDOW = 1800s`)
| Split | Source File | Expected Rows / Notes |
| :--- | :--- | :--- |
| **Benign Train** | `benign/1800/train-bening.csv` *(authors' typo: `bening`)* | `1,710,203` time series from `132,683,119` loaded ISP netflows (`2025-03-05`, 9h 52m; per `train-bening-metadata.txt`) |
| **Benign Test** | `benign/1800/test-bening.csv` | ~328 MB uncompressed CSV (exact count verified in Notebook Section 3–4) |
| **Botnet Train** | `botnet/combined/1800/train.csv` | Combined across 32 botnet captures (captures 15 & 16 have `0` periodic series at `1800`s per `stats.txt`) |
| **Botnet Test** | `botnet/combined/1800/test.csv` | Chronological 30% holdout per capture (exact counts verified in Notebook Section 4) |

---

## 2. Column Dictionary (All 47 Columns)

> **Validation Status Legend:**  
> * **Verified** — Confirmed directly from CSV headers, metadata files, or Oškera et al. (2025).  
> * **To Verify in EDA** — Exact mathematical definition, sign convention, or empirical distribution to be confirmed via `01_eda_periodic_multiflow.ipynb` (and `EnhancedDeCrypto` source if needed).

### A. Metadata & Target Columns (3 — Exclude from ML Features)
| # | Column Name | Dtype (Parquet) | Role | Description | Validation Status | EDA Notes / Range |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 1 | `dataset` | `Utf8` | Metadata | Source flow-file identifier (e.g., `u5_4-train.nflow`, `train_bening_time.bflow`). **Never feed to ML model** (direct class leak). | Verified | *Populate after EDA* |
| 2 | `label` | `Utf8` | Group / Sub-label | Fine-grained class label: `bening` for benign rows, or `<capture_id>-<family>-botnet-cc` (e.g., `10-mirai-hailbot-botnet-cc`) for botnet rows. Use strictly for capture/family grouping and error analysis. | Verified | *Populate after EDA* |
| 3 | `botnet` | `Boolean` | **Target (`y`)** | Binary ground-truth label (`True` = botnet C&C periodic time series, `False` = benign). | Verified | *Populate after EDA* |

### B. Flow Volume Count (1 Feature)
| # | Column Name | Dtype (Parquet) | Group | Description | Validation Status | EDA Notes / Range |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 4 | `nr_netflows` | `Int64` | Count | Number of IP flows (NetFlows) aggregated into this multiflow time series within window $t$ (minimum `10` per `train-bening-metadata.txt`). | Verified | *Populate after EDA* |

### C. Position / Quantile-Style Value Features (12 Features)
| # | Column Name | Dtype (Parquet) | Group | Description | Validation Status | EDA Notes / Range |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 5 | `packet_value` | `Float64` | Packets (value) | Summary/reference value for per-flow packet counts (observed `0` in sample rows; check if constant or quantile/min). | To Verify in EDA | *Populate after EDA* |
| 6 | `packet_value_x` | `Float64` | Packets (value) | Secondary positional/quantile statistic of per-flow packet counts (e.g., Q1/median or lower/upper bound). | To Verify in EDA | *Populate after EDA* |
| 7 | `packet_value_y` | `Float64` | Packets (value) | Tertiary positional/quantile statistic of per-flow packet counts (e.g., Q3/max). | To Verify in EDA | *Populate after EDA* |
| 8 | `bytes_value` | `Float64` | Bytes (value) | Summary/reference value for per-flow byte counts (observed `0` in sample rows; check if constant). | To Verify in EDA | *Populate after EDA* |
| 9 | `bytes_value_x` | `Float64` | Bytes (value) | Secondary positional/quantile statistic of per-flow byte counts. | To Verify in EDA | *Populate after EDA* |
| 10 | `bytes_value_y` | `Float64` | Bytes (value) | Tertiary positional/quantile statistic of per-flow byte counts. | To Verify in EDA | *Populate after EDA* |
| 11 | `duration_value` | `Float64` | Duration (value) | Summary/reference value for per-flow duration in seconds (observed `0` in sample rows; check if constant). | To Verify in EDA | *Populate after EDA* |
| 12 | `duration_value_x` | `Float64` | Duration (value) | Secondary positional/quantile statistic of per-flow durations. | To Verify in EDA | *Populate after EDA* |
| 13 | `duration_value_y` | `Float64` | Duration (value) | Tertiary positional/quantile statistic of per-flow durations. | To Verify in EDA | *Populate after EDA* |
| 14 | `difftimes_value` | `Float64` | Inter-flow time (value) | Summary/reference value for inter-flow time differences (mixed `0` / `0.0` in CSV; check if constant). | To Verify in EDA | *Populate after EDA* |
| 15 | `difftimes_value_x` | `Float64` | Inter-flow time (value) | Secondary positional/quantile statistic of inter-flow time differences (**negative values observed** in both benign and botnet samples). | To Verify in EDA | *Populate after EDA* |
| 16 | `difftimes_value_y` | `Float64` | Inter-flow time (value) | Tertiary positional/quantile statistic of inter-flow time differences (**negative values observed** in botnet sample). | To Verify in EDA | *Populate after EDA* |

### D. Distribution Moments Across Flows in Window (16 Features)
| # | Column Name | Dtype (Parquet) | Group | Description | Validation Status | EDA Notes / Range |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 17 | `packet_mean` | `Float64` | Packets (moments) | Mean packet count per flow in the time series. | Verified | *Populate after EDA* |
| 18 | `packet_std` | `Float64` | Packets (moments) | Standard deviation of packet counts per flow. | Verified | *Populate after EDA* |
| 19 | `packet_skewness` | `Float64` | Packets (moments) | Skewness of packet counts per flow. | Verified | *Populate after EDA* |
| 20 | `packet_kurtosis` | `Float64` | Packets (moments) | Kurtosis of packet counts per flow. | Verified | *Populate after EDA* |
| 21 | `bytes_mean` | `Float64` | Bytes (moments) | Mean byte volume per flow in the time series. | Verified | *Populate after EDA* |
| 22 | `bytes_std` | `Float64` | Bytes (moments) | Standard deviation of byte volumes per flow. | Verified | *Populate after EDA* |
| 23 | `bytes_skewness` | `Float64` | Bytes (moments) | Skewness of byte volumes per flow. | Verified | *Populate after EDA* |
| 24 | `bytes_kurtosis` | `Float64` | Bytes (moments) | Kurtosis of byte volumes per flow. | Verified | *Populate after EDA* |
| 25 | `duration_mean` | `Float64` | Duration (moments) | Mean flow duration (seconds). Audit for capture-point bias. | Verified | *Populate after EDA* |
| 26 | `duration_std` | `Float64` | Duration (moments) | Standard deviation of flow durations. Audit for capture-point bias. | Verified | *Populate after EDA* |
| 27 | `duration_skewness` | `Float64` | Duration (moments) | Skewness of flow durations. | Verified | *Populate after EDA* |
| 28 | `duration_kurtosis` | `Float64` | Duration (moments) | Kurtosis of flow durations. | Verified | *Populate after EDA* |
| 29 | `difftimes_mean` | `Float64` | Inter-flow time (moments) | Mean inter-flow time gap. **Audit sign convention** (negative in botnet row 1, positive in benign row 1) and capture-point bias. | To Verify in EDA | *Populate after EDA* |
| 30 | `difftimes_std` | `Float64` | Inter-flow time (moments) | Standard deviation of inter-flow time gaps (captures beacon jitter). | Verified | *Populate after EDA* |
| 31 | `difftimes_skewness` | `Float64` | Inter-flow time (moments) | Skewness of inter-flow time gaps. | Verified | *Populate after EDA* |
| 32 | `difftimes_kurtosis` | `Float64` | Inter-flow time (moments) | Kurtosis of inter-flow time gaps. | Verified | *Populate after EDA* |

### E. Lomb–Scargle Spectral & Periodicity Features (15 Features)
| # | Column Name | Dtype (Parquet) | Group | Description | Validation Status | EDA Notes / Range |
| :-: | :--- | :--- | :--- | :--- | :--- | :--- |
| 33 | `max_power` | `Float64` | Periodogram | Peak power in the Lomb–Scargle periodogram (strength of dominant periodic component). | Verified | *Populate after EDA* |
| 34 | `max_frequency` | `Float64` | Periodogram | Frequency corresponding to `max_power` (inverse of dominant beacon period). | Verified | *Populate after EDA* |
| 35 | `min_power` | `Float64` | Periodogram | Minimum power value in the Lomb–Scargle spectrum. | Verified | *Populate after EDA* |
| 36 | `min_frequency` | `Float64` | Periodogram | Frequency corresponding to `min_power`. | Verified | *Populate after EDA* |
| 37 | `spectral_energy` | `Float64` | Spectral | Total energy across the periodogram spectrum. | Verified | *Populate after EDA* |
| 38 | `spectral_entropy` | `Float64` | Spectral | Shannon entropy of the normalized power spectrum (low = sharp periodic spike, high = noise-like). | Verified | *Populate after EDA* |
| 39 | `spectral_kurtosis` | `Float64` | Spectral | Peakedness of the power spectrum. | Verified | *Populate after EDA* |
| 40 | `spectral_skewness` | `Float64` | Spectral | Asymmetry of the power spectrum. | Verified | *Populate after EDA* |
| 41 | `spectral_rolloff` | `Float64` | Spectral | Frequency below which a fixed cumulative percentage of spectral energy is concentrated. | Verified | *Populate after EDA* |
| 42 | `spectral_cetroid` | `Float64` | Spectral | Center of mass of the power spectrum *(note authors' typo: `cetroid` instead of `centroid`)*. | Verified | *Populate after EDA* |
| 43 | `spectral_spread` | `Float64` | Spectral | Standard deviation (spread) of the spectrum around the spectral centroid. | Verified | *Populate after EDA* |
| 44 | `spectral_slope` | `Float64` | Spectral | Linear regression slope of the spectral power envelope across frequencies. | Verified | *Populate after EDA* |
| 45 | `spectral_crest` | `Float64` | Spectral | Ratio of peak spectral power to average spectral power (tonality/periodicity sharpness). | Verified | *Populate after EDA* |
| 46 | `spectral_flux` | `Float64` | Spectral | Rate of change between consecutive spectral bins. | Verified | *Populate after EDA* |
| 47 | `spectral_bandwidth` | `Float64` | Spectral | Width of the active frequency band around the spectral centroid. | Verified | *Populate after EDA* |

---

## 3. Known Data Quirks & Open Validation Questions
1. **`*_value` columns (`packet_value`, `bytes_value`, `duration_value`, `difftimes_value`):** Observed as `0` in initial rows—verify in EDA whether they are zero-variance/constant columns across the entire dataset (and therefore candidates to drop).
2. **Negative `difftimes_*` values:** Both benign and botnet sample rows contain negative `difftimes_value_x` (and botnet row 1 has negative `difftimes_mean = -83.16`). Check in EDA whether this reflects overlapping flows (`next_start - prev_end < 0`) or reverse-sorted timestamps, and whether sign differs systematically between benign and botnet.
3. **Source spelling quirks:** Keep exact raw column name `spectral_cetroid` and filenames `train-bening.csv` / `test-bening.csv` in ingestion code; normalize only inside clean downstream pipelines if desired.

---

## 4. Final Validated EDA Summary Table (`WINDOW = 1800s`)
*Run Section 8 of `notebooks/01_eda_periodic_multiflow.ipynb` to generate and paste/export the validated 47-column summary table (dtype, null/NaN/inf counts, benign vs. botnet min/median/max, negative counts, and single-feature train AUC) here.*
