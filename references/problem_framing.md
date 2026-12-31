# ML Problem Framing — Encrypted C2 Traffic Detection

> **Early planning note, kept as a record.** The final study differs: it uses the CESNET-CC25 IP flows, three views and no TLS view. See the [README](../README.md) and the [decision log](../docs/decision_log.md).

**Project:** Machine Learning for Detecting Encrypted Command-and-Control (C2) Traffic  
**Course:** Application of Machine Learning in Information Security (M.S. Research)  
**Status:** Living document — Phase 1 (Data Exploration)

---

## 1. Problem Statement & Security Motivation
Command-and-Control (C2) channels allow adversaries to maintain persistent communication with compromised hosts (issuing instructions, updating configurations, and exfiltrating data). When C2 traffic is encapsulated in TLS 1.2/1.3 or custom encrypted channels, traditional Deep Packet Inspection (DPI) and static IP/domain blacklists fail, while network-wide MITM decryption is often infeasible due to privacy, compliance, and throughput constraints.

This project investigates **payload-independent detection** using passive network metadata—measuring what each observable telemetry view actually adds under strict, leakage-free evaluation.

## 2. Research Questions
* **RQ1 (Incremental Value of Observable Views):** Starting from a flow-level summary baseline, what genuine detection gain is achieved by adding intra-flow packet/record sequences, multi-flow periodicity, or TLS handshake metadata under capture-grouped / endpoint-disjoint splits?
* **RQ2 (Operational Trade-offs):** What trade-offs accompany each observable view—specifically detection latency / observation-window length, statefulness and compute cost, false-alarm rates at low-FPR operating points, and fragility across TLS 1.2 → 1.3 or malleable C2 profiles?

## 3. Observable Views & Dataset Roadmap
| Phase | View | Dataset / Source | Granularity & Role |
| :--- | :--- | :--- | :--- |
| **Phase 1–2 (Current)** | **Multi-Flow Periodicity** | CESNET-CC25 Periodic Multiflow (`zenodo.16753981`, Oškera et al., 2025) | 44 pre-engineered statistical, temporal, and Lomb–Scargle spectral features across 12 window lengths (`300`s–`3600`s). Evaluates periodicity-based detection and window-length sensitivity (RQ2). |
| **Phase 3** | **Single-Flow Summaries & Intra-Flow Sequences** | CESNET-CC25 IP Flows (`zenodo.16753890`) | Raw `ipfixprobe` flows (~194.15M benign, ~160.7K botnet) retaining packet length/direction and inter-packet time sequences. Builds View 1 and View 2 baselines on the same underlying traffic. |
| **Phase 4 (Planned)** | **TLS Handshake Metadata** | CESNET-CC25 Raw PCAPs (`zenodo.16752462`) and/or Cobalt Strike / MTA captures | Extracts ClientHello/ServerHello fields, JA3/JA3S/JA4, and tests TLS 1.2 vs. TLS 1.3 degradation. |

> **Framing Precision:** CESNET-CC25 includes modern encrypted and P2P botnet channels alongside IoT botnet families (`Mirai`, `Gafgyt`, `Hailbot`, `Kaiji`, `Miori`, `Xorbot`) across mixed ports. Frame experiments on CESNET-CC25 accurately as **payload-independent detection** (applicable even when traffic is encrypted), not "100% TLS-encrypted traffic."

## 4. ML Task Definition & Unit of Analysis
* **Task Type:** Supervised binary classification (`botnet = True` vs. `botnet = False`).
* **Unit of Analysis (Phase 1–2):** One **periodic multiflow time series** representing a `(client, server, service)` network dependency within a fixed time window $t \in [300, 3600]$ seconds.
* **Observational Boundary:** In `periodic-multiflow`, any time series that fails the Lomb–Scargle periodicity filter or has too few flows is pre-classified as benign *before* feature extraction. Classifier metrics on this subset therefore measure conditional performance *after* the periodicity filter—full-pipeline recall must also account for botnet captures dropped by the filter.

## 5. Evaluation Protocol & Leakage Safeguards
To prevent the evaluation pitfalls documented in Nguyen-Huu et al. (2026) and Oškera et al. (2025):
1. **No raw network identifiers as features:** Never feed IP addresses, ports, or capture filenames into the model; retain identifiers strictly for grouping and auditing.
2. **In-fold preprocessing only:** Fit all imputers, scalers, encoders, and feature selectors exclusively on training folds—never on the combined dataset.
3. **Dual split evaluation:**
   * **Authors' chronological split (70:30):** Standardized `train` vs. `test` split along the time axis for direct comparability with Oškera et al. (2025).
   * **Capture-grouped / Family-disjoint CV:** Group by capture ID (32 botnet captures) and by malware family (5 families) using `StratifiedGroupKFold` to measure generalization to *unseen* C2 infrastructure and families.
4. **Test-set quarantine:** All EDA, threshold tuning, and feature screening run strictly on the training split.

## 6. Metrics & Operational Targets
Because real networks exhibit extreme class imbalance (benign traffic outnumbers C2 by orders of magnitude), raw accuracy is misleading:
* **Primary metrics:** **PR-AUC (Average Precision)** and **Recall at strict low-FPR thresholds** ($\text{FPR} \le 0.1\%$ and $\text{FPR} \le 1\%$).
* **Secondary metrics:** F1-score, Precision, ROC-AUC, and per-capture / per-family recall breakdown.
* **Operational metrics (RQ2):** Observation window length $t$ required for detection, fraction of botnet captures surviving the periodicity filter, and feature extraction / inference latency.

## 7. Known Confounders & Risks to Audit
* **Capture-point bias:** Botnet traffic in CESNET-CC25 was captured in isolated lab VMs while benign traffic came from the live CESNET3 ISP backbone. Timing features (`difftimes_*`, `duration_*`) must be audited for artificial lab-vs-ISP separation.
* **Periodicity filter blind spots:** Low-frequency or non-periodic C2 beacons drop out at shorter windows (e.g., captures 15 and 16 produce `0` periodic series at `1800`s).
* **Schema & data quirks:** Known typos in source files (`train-bening.csv`, `spectral_cetroid`), mixed int/float formatting (`0` vs `0.0`), and negative values observed in `difftimes_*`—all tracked in [`references/data_dictionary.md`](data_dictionary.md).
