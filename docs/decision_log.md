# Decision log — feature engineering and evaluation

Why each data and feature decision was made, and what evidence supports it. Entries feed the Methodology and Threats-to-Validity sections.

**Rules**
- One entry per decision. Never rewrite an accepted entry: if a decision changes, add a new entry and mark the old one `Superseded by D-xx`.
- Every number must come from a notebook cell, script or dated measurement named under *Evidence*. Unknowns are `[TBD]`.
- Status: `Accepted` (implemented), `Open` (needs a decision), `Superseded`.

**Evidence sources**
- `EDA` = `notebooks/00_eda_from_scratch.ipynb`, §2 profile tables (cell 8). Data: 160,745 botnet flows (32 captures), 2,000,000 benign flows (first 2M rows of `benign/test.csv`).
- `PIPE` = `notebooks/c2_pipeline.ipynb`.

## Summary

| ID | Decision | Status |
|---|---|---|
| D-01 | Exclude IP addresses and ports from model features | Accepted |
| D-02 | Drop the TLS handshake view (V4) | Accepted |
| D-03 | Normalise the `--1` direction token to `-1` | Superseded by D-17 (the rule was wrong) |
| D-04 | Exclude absolute timestamps from model features | Accepted |
| D-05 | Keep TCP flows only; drop the `protocol` feature | Accepted |
| D-06 | Resolve empty per-packet lists with a sensitivity analysis | Superseded by D-15 (outcome recorded there) |
| D-07 | Evaluate with folds disjoint by C2 server | Accepted |
| D-08 | Multi-block, time-stratified benign sample with warm-up | Accepted; 10 blocks × (15 + 10) min, implemented in pipeline v2 |
| D-09 | Choose alarm thresholds on validation data, never on the test fold | Accepted |
| D-10 | Five folds combining benign time blocks and C2 groups | Accepted |
| D-11 | Keep only two-sided flows, then put the client on the source side | Accepted |
| D-12 | Analysis plan, fixed before any pipeline v2 result | Accepted |
| D-13 | Feature implementation for pipeline v2 | Accepted |
| D-14 | Model stage implementation; seed-dependent LightGBM settings | Accepted |
| D-15 | Results of the D-12 analysis plan; D-06 outcome | Superseded by D-18 (V2 numbers affected by D-17) |
| D-16 | Exploratory bootstrap over C2 groups | Method accepted (exploratory); numbers superseded by D-18 |
| D-17 | Read the direction token `--1` as `+1` (corrects D-03); exporter settings | Accepted |
| D-18 | Results of the D-12 plan after the D-17 correction | Accepted |
| D-19 | External test on IoT-23: rules fixed before any score is seen | Accepted |
| D-20 | Results of the external test on IoT-23 | Accepted |
| D-21 | Project layout: Cookiecutter Data Science | Accepted |
| D-22 | RQ2 rerun (delay, cost, evasion): rules fixed before any score is seen | Accepted |
| D-23 | Results of the RQ2 rerun | Accepted |

---

### D-01 · Exclude IP addresses and ports from model features
- **Decision:** `SRC_IP`, `DST_IP`, `SRC_PORT`, `DST_PORT` are never model inputs. IPs are used only to group flows (V3 host pairs, fold assignment).
- **Context:** Identifiers describe *where* a capture was recorded, not *how* C2 behaves.
- **Options considered:** (a) raw values; (b) encoded values (hashing, well-known vs. ephemeral port); (c) exclude.
- **Rationale:** Botnet identifiers are nearly constant, so a model could memorise them and would fail on new infrastructure.
- **Evidence (EDA):**

  | Column | Unique: botnet | Unique: benign |
  |---|---|---|
  | SRC_IP | 2 | 79,920 |
  | DST_IP | 89 | 75,592 |
  | DST_PORT | 728 | 64,377 |

  Botnet source IPs are private lab addresses (example `10.0.0.112`); benign IPs are public (example `73.98.244.162`).
  Own leakage experiment (train with ports/IPs added): `[TBD]`.
- **Consequences / threats:** Some families use fixed ports, so a real signal may be lost. Results are a conservative lower bound.
- **Status:** Accepted.

### D-02 · Drop the TLS handshake view (V4)
- **Decision:** The study uses V1–V3 only.
- **Context:** The original design included a TLS view (JA3/JA4, certificates, SNI).
- **Rationale:** The IP-flow data has no TLS columns, and port 443 is not among the top botnet destination ports.
- **Evidence (PIPE):** §3, cell 9 (TLS fill rate and botnet port counts).
- **Consequences / threats:** RQ1/RQ2 do not cover handshake metadata. State this in Limitations; avoid presenting the study as general "encrypted C2" detection without qualification.
- **Status:** Accepted.

### D-03 · Normalise the `--1` direction token to `-1`
- **Decision:** `to_int()` strips repeated leading minus signs.
- **Context:** Some `PPI_PKT_DIRECTIONS` lists contain `--1`.
- **Options considered:** (a) keep; (b) drop affected rows; (c) normalise.
- **Rationale:** The token appears only in botnet captures. It is an export artefact, not behaviour, and would reveal the label.
- **Evidence (PIPE):** §3, cell 13. Number of affected rows (pipeline v2, `02_pipeline_v2.ipynb` §2): 5,555 botnet flows, 0 benign flows.
- **Consequences / threats:** Other export differences between classes may exist; see D-05 and D-06.
- **Status:** Superseded by D-17 (2026-12-23). The rule was wrong: `--1` means `+1`.

### D-04 · Exclude absolute timestamps from model features
- **Decision:** `TIME_FIRST`, `TIME_LAST` and `PPI_PKT_TIMES` are used only to derive durations and gaps (V1 `duration`, V2 inter-arrival times, V3 inter-flow gaps), never as raw values.
- **Rationale:** The classes were recorded on different dates, so absolute time identifies the capture, not the behaviour.
- **Evidence (EDA):** botnet example `2025-01-14 20:24:26`, benign example `2025-03-05 17:25:08`; the benign sample is one contiguous block of about 18.6 minutes.
- **Additional note:** `PPI_PKT_TIMES` has millisecond resolution (e.g. `.017000`), while `TIME_FIRST` has microseconds. V2 inter-arrival times are therefore accurate only to about 1 ms.
- **Status:** Accepted.

### D-05 · Keep TCP flows only and drop the `protocol` feature
- **Decision:** Filter **both classes** to `PROTOCOL == 6` (TCP) before feature extraction. Remove `protocol` from V1, because it becomes a constant.
- **Context:** `protocol` was a V1 feature (`scripts/cells.py`, `view1`). Botnet traffic is TCP only; benign traffic contains several protocols.
- **Options considered:** (a) keep `protocol` in V1; (b) restrict both classes to TCP; (c) drop only the `protocol` feature.
- **Rationale:**
  - Every non-TCP flow is trivially benign. That reflects dataset composition, not C2 behaviour.
  - Option (c) does not remove the shortcut: in benign traffic, "both TCP flag fields are 0" identifies non-TCP flows exactly, and no botnet flow has both at 0. The model would read protocol from `tcp_flags` instead.
  - Option (b) removes the cause, so no feature can encode protocol. It also makes low-FPR thresholds honest: with 29.3% easy benign flows, a threshold at 0.1% FPR corresponds to roughly 0.14% FPR on benign TCP traffic.
- **Evidence (EDA, protocol counts):**

  | Protocol | Botnet | Benign |
  |---|---|---|
  | 6 TCP | 160,745 (100%) | 1,413,660 (70.68%) |
  | 17 UDP | 0 | 450,755 (22.54%) |
  | 1 ICMP | 0 | 135,337 (6.77%) |
  | 50 ESP | 0 | 237 (0.01%) |
  | 41 IPv6-in-IPv4 | 0 | 11 |

  Benign flows with `TCP_FLAGS == 0` and `TCP_FLAGS_REV == 0`: 586,340, exactly the non-TCP flows. Botnet flows with both at 0: 0.
- **Consequences / threats:**
  - Benign sample shrinks from 2,000,000 to 1,413,660 flows (imbalance about 1 : 8.8).
  - Benign folds (5 contiguous blocks of 400,000) must be rebuilt on the filtered data.
  - All RQ1/RQ2 results must be rerun; earlier results are somewhat optimistic.
  - Scope narrows to TCP-based C2. The dataset contains no non-TCP C2, so this is stated in Limitations rather than lost coverage.
  - After filtering, `tcp_flags` / `tcp_flags_rev` no longer encode protocol and remain valid behavioural features.
- **Implementation:** pipeline v2 data loading (`src/c2_detection/data/filters.py`, `keep_tcp`), before features and fold assignment. The EDA notebook still shows all protocols (by design: it documents the raw data).
- **Status:** Accepted (2026-12-18).

### D-06 · Resolve empty per-packet lists with a sensitivity analysis
- **Decision:** Do not pick a handling method up front. Characterise the empty flows, then run V2 under three variants and let the result decide (procedure below).
- **Context:** An empty list (`[]`) means the flow had no data-carrying packets (e.g. SYN with no answer, handshake only, ACK-only records). All four `PPI_*` columns are empty for the same flows. There are no nulls in the data. The current `view2` fills all V2 features with 0 and sets `ppi_count = 0`, so emptiness is exposed to the model directly.
- **Why this is uncertain:** The empty rate differs between classes. The difference may be **behaviour** (e.g. bots retrying an unreachable C2 server → legitimate signal) or **collection** (e.g. the benign backbone probe recording one side of a conversation → shortcut). The data inspected so far cannot tell these apart.
- **Evidence so far (EDA, all protocols):** empty lists in 7,858 botnet flows (4.9%) vs. 245,426 benign flows (12.3%). After D-05 and D-11 (pipeline v2 evaluation flows, `02_pipeline_v2.ipynb` §2): botnet 4.2%, benign 13.0%. The gap remains, so the sensitivity analysis is still needed.
- **Procedure:**
  1. **Characterise (EDA, TCP only):** per class, for empty flows: TCP flag patterns (SYN-only, RST, FIN), packet counts, and share of one-sided records (`PACKETS_REV == 0`). Mostly one-sided benign records point to a collection artefact; mostly failed SYN retries in botnet point to behaviour.
  2. **Measure (pipeline v2):** run V1 and V1+V2 under three variants on the same folds:

     | Variant | Handling |
     |---|---|
     | A | current: zero-filled V2 features plus `ppi_count` |
     | B | zero-filled V2 features, `ppi_count` removed |
     | C | V2 trained and evaluated only on flows with ≥1 data packet |

  3. **Decision rule:** if V2's gain over V1 (recall at 0.1% and 0.01% FPR, PR-AUC) is similar across A, B and C, keep A and report the check. If the gain shrinks substantially in B or C, emptiness was driving V2: adopt C as the main setting and report A as a comparison. "Substantially" is defined in D-12 (point 5): the gain no longer meets D-12's real-gain rule, or falls to less than half of its value in variant A.
- **Consequences / threats:** Variant C compares views on a subset of flows; report the subset size per class. The threshold for "substantially" must be fixed before seeing results to avoid choosing the variant that looks best.
- **Outcome:** `[TBD]` — record the chosen variant in a new entry that supersedes this one.
- **Status:** Superseded by D-15 (2026-12-23), which records the outcome. The method above was applied unchanged.

### D-07 · Evaluate with folds disjoint by C2 server
- **Decision:** Whole C2-server groups (27 groups) are assigned to folds; benign flows are split into 5 contiguous time blocks of 400,000.
- **Rationale:** Botnet flows are highly repetitive, so a random split would let the model memorise templates seen in training. Several captures share a C2 server, so splitting by capture alone is not enough.
- **Evidence (EDA):** distinct values, botnet vs. benign: `PACKETS` 59 vs. 9,710; `BYTES` 794 vs. 100,160; `PPI_PKT_LENGTHS` 2,444 vs. 785,598. Fold construction: PIPE §5.
- **Consequences / threats:** ROC-AUC is near-perfect for every view, so low-FPR recall and unseen-family results carry the comparison.
- **Status:** Accepted.

### D-08 · Replace the 2M-row benign block with a multi-block, time-stratified benign sample
- **Decision:** Stop using "the first 2,000,000 rows of `benign/test.csv`". Build the benign set from **several time blocks spread across the capture period**, with a **warm-up period** in every block and **whole blocks as fold units**. Fix the parameters below before running pipeline v2.
- **Context:** The 2M figure was a convenience choice (the full `benign/test.csv` is about 29 GB), not a methodological one. No record explains why 2M.
- **Problems with the current sample (evidence, EDA, TCP only after D-05):**
  1. **One time window.** 1,413,660 TCP flows covering **18.6 minutes** of one afternoon (2025-03-05 17:19:51 → 17:38:29). Botnet captures span **1.2 h to 166.9 h (median 25.3 h)** across 32 captures. Benign shows no time-of-day variation.
  2. **V3 is biased in favour of botnet.** V3 uses a 15-minute look-back. Only **239,565 benign TCP flows (16.9%)** start at least 15 minutes after the block begins, so 83% of benign flows have a truncated history. Botnet captures are long, so almost all botnet flows have a full window. V3's measured gain may partly reflect this asymmetry, not C2 timing.
  3. **Low-FPR thresholds rest on few flows.** With 5 folds, each test fold has about 283k benign TCP flows; at 0.01% FPR the threshold is decided by about 28 flows, which is a noisy estimate.
  4. **Folds are short.** 5 contiguous benign blocks of ~3.7 minutes each; train and test benign come from minutes of the same afternoon.
- **Design (good-practice principles applied):**

  | Principle | Design choice |
  |---|---|
  | Representative sampling | `K` blocks spread over the available time range, stratified by time of day (morning, afternoon, evening; night is not in the data) |
  | Equal observation conditions for both classes | Each block lasts `warm-up + evaluation` minutes. The first 15 min (= V3 look-back) is **warm-up**: used only to compute V3 history, never scored. Apply the same warm-up to the start of each botnet capture. |
  | No temporal leakage | Whole benign blocks are assigned to folds; a block is never split between train and test |
  | Sample size from a stated requirement | Size the benign set so the strictest reported FPR has at least `M` expected false positives per test fold (`n_benign_per_fold × FPR ≥ M`). If unaffordable, report that FPR level with a bootstrap confidence interval or drop it. |
  | Check rather than assume | Learning-curve check: grow the benign set and confirm low-FPR recall stabilises. Report per-block protocol mix and flow rate to show the blocks differ. |
  | Reproducibility | Block start times and seeds fixed in the pipeline v2 config and recorded here |

- **Benign time coverage (measured 2026-12-18):** the dataset page (Zenodo 16753890) states only that flows are split "chronologically into training and test parts (about 70:30)"; it gives no dates. Measured with one streaming pass over `benign.tar.gz` (`scripts/benign_time_profile.py` → `data/ip-flow-data/benign_minute_counts.csv`, flows counted per minute of `TIME_FIRST` and per protocol):

  | File | Flows | `TIME_FIRST` range | Span | TCP share | Flows per hour (min / median / max) |
  |---|---|---|---|---|---|
  | `benign/train.csv` | 132,683,119 | 2025-03-05 07:34 → 17:26 | 9 h 52 min | 74.0% | 4.2M / 11.9M / 19.0M |
  | `benign/test.csv` | 61,467,627 | 2025-03-05 17:19 → 23:59 | 6 h 40 min | 71.2% | 5.9M / 9.7M / 10.2M |

  - All benign traffic is from **one day, 07:34–23:59**. There is no night-time traffic (00:00–07:34) and no second day. No minute inside either range is missing.
  - Row counts match the Zenodo figures exactly (194,150,746 flows in total).
  - **Edges are incomplete.** Flows per minute ramp up at the start and fall at the end of the day. Inferred cause (not documented): rows are assigned by export (end) time, so flows still open at a cut are recorded elsewhere or not at all.

    | Edge | Minutes | Evidence (all flows per minute) | Complete data elsewhere? |
    |---|---|---|---|
    | Start of day | 07:34–07:38 | 886 → 52,001, then ~219k–283k from 07:39 | No: before the capture started |
    | Train/test boundary | 17:19–17:26 | `test.csv` alone: 1 → 163,457. `train.csv` + `test.csv` combined: flat 162,697–172,802 | **Yes: the missing flows are in `train.csv`** |
    | End of day | 23:57–23:59 | 96,452 → 64,783 → 5,927 (normal ~110k–117k) | No: after the capture ended |

  - **Rules for block selection:** (1) pool both files, which makes the train/test boundary complete; (2) use only 07:39–23:56 (start and end edges excluded); (3) do not take a block from a single file across 17:19–17:26.
  - The current 2M sample (17:19–17:38) is the first 18.6 minutes of `test.csv` alone, so its first ~6 minutes are missing most of their flows (e.g. 17:21: 12,144 in `test.csv` vs. 171,564 when both files are combined).
  - Traffic rate varies about 4× over the day (peak 08:00–10:00), so blocks from different hours are genuinely different conditions.
  - TCP flows per minute: about 109k in `test.csv`, about 165k in `train.csv`. Even a 5-minute evaluation window gives roughly 0.5–0.8M TCP flows.
- **Parameters:**
  - **Pool both benign files** into one time range, usable 07:39–23:56. The dataset's own train/test split is not used; folds come from blocks. *Accepted 2026-12-18.*
  - **Starting design: 10 blocks × (15 min warm-up + 5 min evaluation)**, 2 blocks per fold. The final size comes from the learning-curve check. *Accepted 2026-12-18.*
  - Time-of-day strata available: morning (07:39–12:00), afternoon (12:00–17:19), evening (17:26–23:56). Night is not available: state as a limitation.
  - Check: 2 blocks × 5 min × ~110k–165k TCP flows per minute ≈ 1.1–1.6M benign TCP flows per test fold, which meets `M = 50` at 0.01% FPR (≥ 500k needed). **Revised by D-11:** keeping only two-sided flows (~40% of benign) reduces this to roughly 0.45–0.65M, borderline; the evaluation window may need to grow to about 10 minutes.
  - **Block start times and fold assignment (set in `src/c2_detection/config.py`, 2026-12-18).** Each fold pairs two different times of day; warm-up starts at the time shown:

    | Fold | Block 1 | Block 2 | Validation in round |
    |---|---|---|---|
    | 0 | 07:45 morning | 17:45 evening | 1 |
    | 1 | 09:25 morning | 19:25 evening | 2 |
    | 2 | 11:05 morning | 14:25 afternoon | 3 |
    | 3 | 12:45 afternoon | 21:05 evening | 4 |
    | 4 | 16:05 afternoon | 22:45 evening | 0 |

  - **Evaluation window raised from 5 to 10 minutes.** With 5 minutes, folds 3 and 4 had 459,235 and 444,532 benign evaluation flows, below the 500,000 needed for `M = 50` at 0.01% FPR. With 10 minutes every fold passes: 1,204,073 / 1,250,679 / 1,027,298 / 919,251 / 859,718 (fold 0–4). Blocks are extracted with 10 evaluation minutes, so no re-extraction was needed.
  - `M = 50` is kept as proposed.
- **Options considered:** (a) keep the 2M block (rejected: problems 1–4); (b) one longer contiguous block (fixes problem 2 only); (c) random flow-level sample over the whole file (breaks V3, which needs consecutive flows); (d) multiple time blocks with warm-up (chosen).
- **Consequences / threats:**
  - Extraction requires a streaming pass over the full benign file to reach later blocks; compute cost `[TBD]`.
  - All RQ1/RQ2 results must be rerun; V3's reported gain may shrink.
  - Benign traffic still comes from one network (CESNET backbone); multiple blocks improve time coverage, not network diversity. State in Limitations.
- **Status:** Accepted (design, 2026-12-18); parameters pending.

### D-09 · Choose alarm thresholds on validation data, never on the test fold
- **Decision:** The alarm cutoff for each target false-positive rate (1%, 0.1%, 0.01%) is chosen on **validation benign flows taken from the training side**, then frozen and applied unchanged to the test fold.
- **Context (the problem):** A model gives each flow a risk score; flows above the cutoff raise an alarm. The current pipeline picks the cutoff from the benign flows of the **test fold** and then reports performance on those same flows (`scripts/cells.py`: Cell 2 uses `oof.loc[(meta.label == 0) & (fold == k), name].quantile(0.999)`; Cell 6 uses `np.quantile(... feats.loc[ben_k, cs] ...)` with `ben_k` = benign flows of test fold `k`). This is like setting the grading rule after seeing the exam answers: the false-positive rate is exactly on target by construction, and detection results look somewhat better than they would on new traffic.
- **Rule, per outer fold `k`:**
  1. **Split:** the 4 non-test folds form the training side. The benign blocks of one of them (proposed: fold `(k + 1) mod 5`) are held out as **validation** and not used for training.
  2. **Train** the model on the remaining training data.
  3. **Choose the cutoff:** score the validation benign flows; the cutoff for a target FPR is the matching quantile (e.g. the 99.9th percentile for 0.1% FPR).
  4. **Freeze** the cutoff.
  5. **Test:** apply it to fold `k` and report both the **recall** (share of botnet flows caught) and the **realised FPR** (share of test benign flows flagged).
- **Why report the realised FPR:** validation and test blocks come from different times of day, so the realised FPR can differ from the target. That gap is a real operational effect (the alarm rate drifts over the day) and is reported, not corrected.
- **Sample-size check:** validation = 2 benign blocks × 5 min ≈ 1.1–1.6M TCP flows, so the 0.01% cutoff rests on more than 100 flows (meets `M = 50` from D-08).
- **Consequences / threats:**
  - Each model trains on slightly less benign data (3 of 4 training folds' benign blocks).
  - All results based on test-fold thresholds (RQ1 low-FPR recall, RQ2 time-to-first-alert and evasion) must be recomputed. Earlier numbers are reported as optimistic, if at all.
  - Threshold-free metrics (ROC-AUC, PR-AUC) are unaffected by this rule.
- **Status:** Accepted (2026-12-18). Validation-fold choice `(k + 1) mod 5` is a proposed default, to confirm when building pipeline v2.

### D-10 · Five folds combining benign time blocks and C2 groups
- **Decision:** Evaluation uses **5 folds**. Each fold holds out **2 whole benign blocks from different times of day** (D-08) and **5–6 whole C2 groups** (D-07). Five rounds rotate the folds: in round `k`, fold `k` is the test fold, the benign blocks of fold `(k + 1) mod 5` are the validation set for choosing the cutoff (D-09), and everything else is training data.

  ![How the 5-fold evaluation works](figures/d10_fold_design.webp)

- **Context:** Benign traffic is grouped by time block and botnet traffic by C2 server. Each fold needs a rule for holding out groups from both at once, with every group kept whole so the model is always tested on time periods and servers it did not train on.
- **Rules:**

  | Element | Rule |
  |---|---|
  | Number of folds | 5 |
  | Benign per fold | 2 blocks from different times of day (morning / afternoon / evening) |
  | Botnet per fold | 5–6 whole C2 groups; keep the current assignment (largest groups first, each to the fold with the fewest botnet flows) |
  | Pairing of blocks and C2 groups within a fold | Arbitrary: a fold only guarantees that its contents were unseen during training |
  | Training data in round `k` | Botnet: C2 groups of the 4 other folds. Benign: blocks of the 3 folds that are neither test nor validation. |
  | Warm-up | The first 15 min of every benign block and every botnet capture is used only to build V3 history; never trained on or scored |
  | Reported with results | Malware-family mix of each test fold |

- **Options considered:**

  | Folds | Good | Bad |
  |---|---|---|
  | 3 | Large test sets | Only 3 results; hard to tell whether a gain is real |
  | **5 (chosen)** | Balanced size and number of tests; same as the current pipeline, so old and new results compare directly | Folds differ in difficulty, so results vary between folds |
  | 27 (one C2 group each) | Per-server results | Very few botnet flows per test; 27 × seeds × feature sets is expensive |

  The number of folds is a judgement call; everything else follows from D-07, D-08 and D-09.
- **Evidence:**
  - Current C2-group assignment (`c2_pipeline.ipynb` §5): 27 C2 groups, 31,557–34,073 botnet flows per fold (before the TCP filter and warm-up; all botnet flows are TCP, so D-05 does not change these counts).
  - Warm-up cost (measured 2026-12-18): 1,924 of 160,745 botnet flows (1.2%) fall in the first 15 min of their capture. Small captures lose more, e.g. `30-u11_8` 16 of 75 flows (21%), `12-u7_4` 20 of 126 (16%).
- **Scope:** These folds measure detection of **new C2 servers from known families**: a family usually appears in training through other servers. Detection of **unseen families** is a separate experiment (leave-one-family-out, `c2_pipeline.ipynb` §10).
- **Consequences / threats:**
  - Folds are balanced by botnet flow count, not by family, so one fold may be dominated by one family; hence the family mix is reported.
  - The warm-up removes a larger share of very small captures; mention in Limitations.
- **Status:** Accepted (2026-12-18).

### D-11 · Keep only two-sided flows, then put the client on the source side
- **Decision:**
  1. Keep only flows with traffic in **both directions** (`PACKETS_REV > 0`) in both classes.
  2. For the remaining flows, **orient each flow client → server**: if `SRC_PORT < 1024` and `DST_PORT >= 1024`, swap source and destination (IPs, ports, packet and byte counts, TCP flags, and the sign of every `PPI_PKT_DIRECTIONS` value).
  Both steps run in data loading, after the TCP filter (D-05) and before feature extraction and fold assignment.
- **Context:** The direction sign (+1/−1) is relative to whichever side the probe saw first. For V1 ratios and V2 signed lengths to mean the same thing in both classes, the source must be the same role (the client) in both.
- **Evidence (measured 2026-12-18; TCP flows; botnet: all 160,745; benign: current 2M sample, 1,413,660 TCP flows):**

  Orientation, by port numbers (a port below 1024 marks the server side):

  | Orientation | Botnet | Benign |
  |---|---|---|
  | Client is source (`DST_PORT < 1024`, `SRC_PORT >= 1024`) | 12.7% | 55.8% |
  | Server is source (`SRC_PORT < 1024`, `DST_PORT >= 1024`) | 0% | 25.9% |
  | Both ports ≥ 1024 (ports cannot tell) | 87.3% | 18.2% |

  - Botnet: the source is the infected lab host (`10.x`) in 100% of flows, so botnet flows are always bot → C2.
  - Benign: `SRC_PORT = 443` in 20.5% of flows.

  One-sided flows (`PACKETS_REV = 0`):

  | | Botnet | Benign |
  |---|---|---|
  | One-sided flows | 0.8% | 59.7% |
  | Benign, excluding the incomplete first minutes (from 17:26) | — | 60.0% |
  | Among benign "server is source" flows | — | 89.9% |

  - One-sided benign flows are full conversations seen from one side, not tiny failed connections: median 10 packets vs. 11 for two-sided flows.
  - Inferred cause (not documented): asymmetric routing on the backbone, so the probe sees only one direction of many connections. The botnet lab sees both directions.
- **Why this is a shortcut:** "no reverse traffic → benign" is correct for about 60% of benign flows and almost no botnet flows, and it is not C2 behaviour. It reaches every view: V1 (`pkts_rev`, `bytes_rev`, ratios, `tcp_flags_rev`) and V2 (all directions +1, zero direction changes). It may explain much of the near-perfect ROC-AUC reported so far.
- **Options considered:**
  - (a) Keep all flows (rejected: shortcut stays).
  - (b) Drop reverse-direction features only (rejected: one-sidedness still leaks through V2 directions and direction changes, as with `protocol` in D-05).
  - (c) Keep two-sided flows only, then orient client → server (chosen).
- **Consequences / threats:**
  - Botnet keeps 99.2% of flows; benign keeps about 40%.
  - D-08 sizing: 2 blocks × 5 min then gives roughly 0.45–0.65M benign flows per test fold, borderline for `M = 50` at 0.01% FPR (≥ 500k needed). The evaluation window may need to grow to about 10 minutes; confirm with the learning-curve check.
  - Flipped to client-as-source in pipeline v2: 830,232 of 13,161,602 two-sided benign flows (6.3%); 0 botnet flows.
  - **Recheck on the D-08 blocks (pipeline v2):** one-sided share per block is 59.9%–70.4% (overall 64.0%) across all 10 blocks, so the one-sided problem holds at every time of day. Botnet: 0.76%.
  - For flows where both ports are ≥ 1024 (benign 18.2%, botnet 87.3%), ports cannot tell which side is the client. Botnet orientation is known (lab host = client); for benign these flows are left as recorded. Residual risk: state in Limitations.
  - The study then covers connections visible in both directions; detection on one-sided (asymmetric) traffic is out of scope. State in Limitations.
  - Results so far were computed with one-sided flows included and must be rerun.
  - D-06 (empty packet lists) must be re-measured after this filter.
- **Status:** Accepted (2026-12-18).

### D-12 · Analysis plan, fixed before any pipeline v2 result
- **Decision:** v2 results are judged only by the rules below, written down before any v2 result exists. Changing a rule after seeing results requires a new entry that says so.
- **Why:** Without fixed rules it is easy, even unintentionally, to choose the metric, setting or comparison that looks best after the fact.
- **1. Main metric (decides RQ1):** recall at **0.1% target FPR**, with the cutoff chosen on validation benign flows (D-09), on two-sided TCP flows (D-05, D-11). The **realised FPR** on the test fold is always reported next to it.
  - Not 0.01%: after D-11 it rests on about 50 benign flows per fold, too few to decide on.
- **Secondary metrics (reported, not used to decide):** recall at 1% and 0.01% FPR, PR-AUC, ROC-AUC, recall per malware family, and the RQ2 measures (observation latency, extraction cost and state, evasion robustness).
- **2. Comparisons that count (confirmatory), all against the V1 baseline:**

  | Comparison | Question |
  |---|---|
  | V1 vs. V1+V2 | Do within-flow packet sequences add value? |
  | V1 vs. V1+V3 | Does multi-flow timing add value? |
  | V1 vs. V1+V2+V3 | Do all views together add value? |

  Any other analysis (V2 or V3 alone, other combinations, analyses added after seeing results) is labelled **exploratory**.
- **3. Fairness rules:**
  - Same model (LightGBM) with the **same fixed hyperparameters** for every feature set; no tuning. A gain is then attributable to the view, not to tuning.
  - Same folds (D-10), same flows, and same seeds for every feature set.
  - **5 seeds** per feature set and fold.
- **4. When a gain is real:** for each fold, compute the difference *(feature set − V1)* in the main metric, averaged over the 5 seeds. A gain is **real** only if:
  1. the mean difference over the 5 folds is positive, **and**
  2. the difference is positive in **at least 4 of 5 folds**, **and**
  3. the mean difference is larger than **twice the seed-to-seed standard deviation of V1** (standard deviation across seeds within a fold, averaged over folds).

  Otherwise the result is reported as "no clear gain". A loss is judged by the same rule with the sign reversed.
- **5. D-06 threshold:** V2's gain "shrinks substantially" in variant B or C if it no longer meets the rule in point 4, or falls to less than half of its value in variant A.
- **6. Reporting rule:** every result defined here is reported, including unfavourable ones.
- **Options considered:**
  - Main metric: recall at 0.1% FPR (chosen) vs. PR-AUC (needs no cutoff but is less operational).
  - Seeds: 5 (chosen) vs. 3 (cheaper, less stable).
  - Real-gain rule: fold count plus seed variation (chosen, simple to explain) vs. bootstrap confidence intervals over C2 groups (more formal, harder to explain; may be added as exploratory).
- **Status:** Accepted (2026-12-18).

### D-13 · Feature implementation for pipeline v2
- **Decision:** V1–V3 keep the original feature definitions, with four deliberate changes:
  1. **V1 drops `protocol`** (constant after D-05): 12 features instead of 13.
  2. **V3 history stays inside one botnet capture or one benign block.** The original grouped by IP pair across all captures; captures that share a C2 server and lab address could then share history.
  3. **`gap_cv` = −1 when there is no gap standard deviation.** The original divided the −1 placeholder by the mean, giving small negative values (a bug).
  4. **Flows with identical start times in the same host pair** are all inside each other's V3 window (polars `rolling_*_by` semantics). The original counted only the tied flows earlier in file order.
- **Also:** V1 and V2 are computed on evaluation flows only; V3 on warm-up + evaluation flows, then warm-up rows are dropped (D-08). Feature sets are selected by view name (`feature_set(cols, ["V1", "V3"])`), not by column position (the original used `cols[:13]`, `cols[13:37]`, `cols[37:]`).
- **Evidence (equivalence check against `scripts/cells.py` on a 160k-flow sample of whole host pairs):**
  - V1 and V2: identical up to floating-point precision (max abs difference < 1e-8).
  - V3: `gap_prev` identical; other V3 columns differ only on rows with tied timestamps (1,084 of 160k rows, 0.7%), on `gap_cv` rows affected by change 3, and by floating-point noise in the original (relative difference ≤ 1e-5).
- **Result (`02_pipeline_v2.ipynb` stage 2):** 5,418,620 evaluation flows (157,601 botnet, 5,261,019 benign); V1 12, V2 24, V3 7 features; no missing or infinite values.
  - Share of evaluation flows whose host pair had an earlier flow within 15 minutes: botnet 100%, benign 85.4%. Before the warm-up (D-08), only 16.9% of benign flows even had a full 15-minute window, so this difference now reflects behaviour rather than truncated history.
  - Empty packet lists among evaluation flows: botnet 4.2%, benign 13.0% (input to D-06).
- **Still to document:** why these specific features, N = 10 and the 900 s window (see list below).
- **Status:** Accepted (2026-12-18).

### D-14 · Model stage implementation; seed-dependent LightGBM settings
- **Decision:** Implement D-09, D-10, D-12 and D-06 as `src/c2_detection/models/run.py`, with one change to the inherited LightGBM settings: add **row subsampling 0.8 (every iteration) and column subsampling 0.8**, so that the 5 seeds of D-12 produce different models.
- **Why the change is needed:** `scripts/cells.py` used `n_estimators=300, learning_rate=0.05, num_leaves=63` and no subsampling. LightGBM is then almost deterministic: on a 330k-flow sample (30k botnet, 300k benign, all 43 features), seeds 0 and 1 gave predictions differing by at most 8.6e-5; with the 0.8/0.8 subsampling the maximum difference was 8.7e-4 (measured 2026-12-18). With no seed variation, D-12 point 4.3 (gain > 2 × V1's seed SD) is satisfied by any positive difference, and the 5 seeds add nothing. Subsampling is applied identically to every feature set, so D-12's fairness rule still holds.
- **Implementation choices:**

  | Item | Choice |
  |---|---|
  | Experiments | `V1`, `V1+V2`, `V1+V3`, `V1+V2+V3` (D-12 confirmatory = D-06 variant A); `V1+V2_B` (no `ppi_count`); `V1_C`, `V1+V2_C` (flows with ≥ 1 data packet). 7 × 5 rounds × 5 seeds = 175 runs |
  | Round `k` | test = fold `k`; validation = benign blocks of fold `(k+1) mod 5` (D-09 default confirmed); training = all else, including botnet of the validation fold (D-10) |
  | Cutoff | alarm if score > cutoff; cutoff = the (⌊FPR·n⌋+1)-th highest validation benign score, so validation FPR ≤ target and ties never alarm |
  | Seed | sets `bagging_seed` and `feature_fraction_seed`. Feature binning is built once per round and feature set and shared by all seeds, so seeds differ only in subsampling |
  | Variant C | cutoff, training and test all on flows with ≥ 1 data packet; D-12 point 4.3 uses the seed SD of `V1_C`, not `V1` (interpretation of D-12 for a subset baseline) |
  | Families | capture → family map copied from `notebooks/c2_pipeline.ipynb` (`config.FAMILY`) |
  | Outputs | one JSON per run in `results/v2/runs/`; botnet test scores per run in `data/v2/scores/` (for per-family recall and RQ2) |

- **Smoke test (2026-12-18; round 0, seeds 0–1, all botnet + 5% of benign, scratch output):** all 7 experiments ran in about 3 s per fit; realised FPR at the 0.1% target was 0.00085–0.00126. Round 0's test fold contains only Mirai captures (33,655 botnet flows). These numbers are a code check on a subsample, not results, and are not used for any decision.
- **Options considered:** (a) keep the inherited settings and drop D-12 point 4.3 (rejected: changes a pre-registered rule); (b) keep the inherited settings and vary only the binning sample (rejected: variation too small to be meaningful); (c) add 0.8/0.8 subsampling (chosen).
- **Sampling check before the full run (2026-12-22, LightGBM 4.7.0, 5% benign sample):**
  - `bagging_freq=1` is required: with the default 0, `bagging_fraction=0.8` alone gave identical predictions for seeds 0 and 1.
  - Trees of V1, V2, V3, V1+V2, V1+V3 and V1+V2+V3 each used 80.0% of the training rows. All read the same `config.LGBM_PARAMS`; the same seed reproduced identical predictions.
  - Every run now verifies the row share from its fitted trees and stops if bagging is inactive. It stores the settings and the share in its JSON, and `collect()` refuses to combine runs made with different settings.
  - Column subsampling is the same *fraction* (0.8) for every feature set, so the number of columns per tree grows with the feature set.
- **Limitation:** seed-to-seed variation stays small even with subsampling (330k-flow sample, 300 trees, in-sample: maximum prediction difference 1.7e-3, mean 4e-8). D-12 point 4.3 is therefore a weak filter, and the 4-of-5-folds rule carries most of the weight. Seed SD measures training randomness, not generalisation to unseen C2 servers. A bootstrap over C2 groups will be added as an **exploratory** analysis (allowed by D-12); it does not change the verdict rule.
- **Status:** Accepted (2026-12-22), before any full v2 run.

### D-15 · Results of the D-12 analysis plan; D-06 outcome
- **Decision:** Report the verdicts below exactly as the D-12 rules give them, together with the capture-level caveat. Keep D-06 variant A as the main setting and report B and C next to it.
- **Evidence:** `02_pipeline_v2.ipynb` stage 3; `results/v2/runs/` (175 of 175 runs, 2026-12-22; row share 0.800 in every run).
- **Confirmatory result (recall at 0.1% target FPR, mean over 5 folds and 5 seeds; V1's seed SD 0.0013, threshold 0.0027):**

  | Feature set | Recall | Realised FPR | Difference vs. V1 | Folds positive | Verdict (D-12) |
  |---|---|---|---|---|---|
  | V1 | 0.9018 | 0.00104 | – | – | baseline |
  | V1+V2 | 0.8527 | 0.00095 | −0.0491 | 3 of 5 | no clear gain |
  | V1+V3 | 0.9161 | 0.00097 | +0.0143 | 5 of 5 | **real gain** |
  | V1+V2+V3 | 0.9325 | 0.00098 | +0.0306 | 4 of 5 | **real gain** |

- **Difference vs. V1 per fold:**

  | Fold | V1 recall | V1+V2 | V1+V3 | V1+V2+V3 |
  |---|---|---|---|---|
  | 0 | 0.9988 | −0.5127 | +0.0012 | −0.1165 |
  | 1 | 0.9988 | +0.0010 | +0.0011 | +0.0010 |
  | 2 | 0.9914 | +0.0050 | +0.0050 | +0.0055 |
  | 3 | 0.7836 | −0.0018 | +0.0003 | +0.0013 |
  | 4 | 0.7367 | +0.2630 | +0.0636 | +0.2619 |

- **Secondary metrics (mean over folds):**

  | Feature set | Recall at 1% FPR | Recall at 0.01% FPR | PR-AUC | ROC-AUC |
  |---|---|---|---|---|
  | V1 | 0.9040 | 0.7601 | 0.9456 | 0.9906 |
  | V1+V2 | 0.9190 | 0.7524 | 0.9350 | 0.9913 |
  | V1+V3 | 0.9589 | 0.9007 | 0.9722 | 0.9970 |
  | V1+V2+V3 | 0.9602 | 0.7732 | 0.9704 | 0.9979 |

- **D-06 outcome:** V2's difference is −0.0491 in A, −0.0594 in B and +0.0578 in C (C: 4 of 5 folds positive, but below 2 × the seed SD of `V1_C`, 0.1790). No variant shows a real gain, so there is no V2 gain that emptiness could explain, and the D-06 rule does not select a variant. A stays the main setting because it is the one D-12's confirmatory comparisons use.
- **Exploratory, capture level (seed-averaged recall):**
  - Capture `1-u4` (Gafgyt, 8,272 flows, fold 4) drives both gains: V1 0.000, V1+V3 0.251, V1+V2 and V1+V2+V3 1.000.
  - V1+V3 is unstable on fold 4: recall ranges from 0.738 to 0.992 over the 5 seeds.
  - V2 lowers recall on both captures of fold 0 (Mirai `7-u6_3`, `8-u8_3`): 0.999 to about 0.48–0.50; 0.882 with V3 added. Cause: `[TBD]`.
  - `6-u8_2` (Kaiji), `25-u9_7` (Xorbot) and `15-u10` (Mirai) stay at or below 0.034 for every feature set. Kaiji and Xorbot have one capture each, so they are unseen families at test time.
- **Status:** Superseded by D-18 (2026-12-23): the V2 numbers were computed with the D-03 error. V1 and V1+V3 numbers are unaffected.

### D-16 · Exploratory bootstrap over C2 groups
- **Decision:** Report 95% intervals from a paired bootstrap that resamples whole C2 groups. **Exploratory**: it was planned in D-14 before the full run, but its details were fixed after the D-15 results were known. It does not change any D-12 verdict.
- **Why:** D-12's seed SD measures training randomness only. Flows of one C2 server are not independent, so the effective sample is 27 C2 groups, not 157,601 flows.
- **Method (`src/c2_detection/evaluation/bootstrap.py`):** recall at 0.1% target FPR per C2 group, averaged over seeds; 10,000 draws; the same groups are drawn for both feature sets; percentile intervals. Three ways of averaging:
  - **flow:** all 27 groups resampled, every flow counts equally;
  - **group:** all 27 groups resampled, every C2 server counts equally;
  - **fold:** resampled within folds, mean over folds (the D-12 statistic). Fold 0 has a single C2 group and contributes no variation, so this interval is too narrow.
- **Result (`results/v2/bootstrap_c2_groups.csv`), difference vs. V1 [95% interval]:**

  | Comparison | flow | group | fold |
  |---|---|---|---|
  | V1+V2 | −0.056 [−0.245, +0.179] | +0.023 [−0.049, +0.116] | −0.049 [−0.103, +0.038] |
  | V1+V3 | +0.014 [−0.001, +0.049] | +0.015 [−0.000, +0.037] | +0.014 [−0.001, +0.037] |
  | V1+V2+V3 | +0.029 [−0.053, +0.186] | +0.043 [−0.007, +0.126] | +0.031 [−0.024, +0.118] |

  - Every interval includes zero. V1+V3 comes closest to excluding it (lower bounds −0.0008, −0.0004, −0.0009).
  - **Leave one C2 group out (no retraining, D-12 statistic):** without the server of `1-u4` (`38.134.189.10`), V1+V3 falls to +0.0009, below the 0.0027 threshold, and V1+V2+V3 to −0.0220. Neither would be a real gain.
- **Reading:** the D-12 gains hold for this set of C2 servers. The data do not show that they carry over to other servers.
- **Checks:** the fold estimates equal the D-15 differences; an independent resampling loop gave nearly the same flow interval for V1+V3 ([−0.0007, +0.0482]); with simulated noise and no true difference, the group interval excluded zero in 6.3% of 300 trials (nominal 5%).
- **Limitations:** models and cutoffs are held fixed, so retraining and benign-traffic uncertainty are not covered; 27 groups with a few dominant ones make percentile intervals approximate.
- **Status:** Method accepted as exploratory (2026-12-23); the result table is superseded by D-18.

### D-17 · Read the direction token `--1` as `+1` (corrects D-03); exporter settings
- **Decision:** `--1` in `PPI_PKT_DIRECTIONS` is read as `+1`. Any other unknown direction token stops the pipeline. All experiments that use V2 were rerun (D-18).
- **When this was found:** 2026-12-23, **after** the D-15 results were known, while checking whether CC25's flows can be rebuilt from its PCAPs for an external test. The correction follows from the raw packets, not from its effect on the results. No D-12 rule was changed.
- **Evidence (`scripts/check_exporter_cc25.py`; CC25 PCAPs, Zenodo 16752462):**

  | Reading of `--1` | Published flows whose directions match the raw packets |
  |---|---|
  | `-1` (D-03) | 155,190 of 160,745 |
  | `+1` | **160,745 of 160,745** |

  - Probable cause (inferred, not documented): flows were turned to put the lab host first by prefixing a minus sign, so `-1` became `--1`.
- **Exporter settings:** ipfixprobe 5.8.0, storage `cache;active=300;inactive=30`, process `pstats` (no zero-length packets). With these, all 160,745 published botnet flows are reproduced with every field identical. 60 extra flows appear in the rebuilt set. The settings are not reported by the authors. CC25 has no benign PCAPs, so the benign side cannot be checked.
- **What was affected:** 5,555 raw botnet flows; 5,533 evaluation flows (3.5% of botnet, 0 benign), only in `len_0`–`len_9` and `dir_changes`. Per fold: 214 / 1,224 / 392 / 3,396 / 307. Most affected capture: Xorbot `25-u9_7` (2,632 evaluation flows). V1 and V3 features, row order and labels are identical, so V1, V1+V3 and V1_C runs stay valid.
- **Consequences / threats:** the original pipeline (`scripts/cells.py`, `c2_pipeline.ipynb`) contains the same error, so its V2 results are affected too. Pre-correction outputs are kept locally in `data/v2/pre_d17/`.
- **Status:** Accepted (2026-12-23).

### D-18 · Results of the D-12 plan after the D-17 correction
- **Decision:** These results replace D-15 and the result table of D-16. Rules, folds, seeds and model settings are unchanged. D-06 variant A stays the main setting.
- **Evidence:** `02_pipeline_v2.ipynb` stage 3; `results/v2/runs/` (75 unaffected runs of 2026-12-22, 100 V2 runs repeated 2026-12-23).
- **Confirmatory result (recall at 0.1% target FPR; threshold 2 × V1 seed SD = 0.0027):**

  | Feature set | Recall | Before D-17 | Realised FPR | Difference vs. V1 | Folds positive | Verdict (D-12) |
  |---|---|---|---|---|---|---|
  | V1 | 0.9018 | 0.9018 | 0.00104 | – | – | baseline |
  | V1+V2 | 0.8250 | 0.8527 | 0.00101 | −0.0768 | 3 of 5 | no clear gain |
  | V1+V3 | 0.9161 | 0.9161 | 0.00097 | +0.0143 | 5 of 5 | **real gain** |
  | V1+V2+V3 | 0.9184 | 0.9325 | 0.00097 | +0.0165 | 4 of 5 | **real gain** |

  No verdict changed.
- **Difference vs. V1 per fold:**

  | Fold | V1 recall | V1+V2 | V1+V3 | V1+V2+V3 |
  |---|---|---|---|---|
  | 0 | 0.9988 | −0.6428 | +0.0012 | −0.1857 |
  | 1 | 0.9988 | +0.0010 | +0.0011 | +0.0010 |
  | 2 | 0.9914 | +0.0050 | +0.0050 | +0.0054 |
  | 3 | 0.7836 | −0.0016 | +0.0003 | +0.0011 |
  | 4 | 0.7367 | +0.2543 | +0.0636 | +0.2607 |

- **Secondary metrics (mean over folds):**

  | Feature set | Recall at 1% FPR | Recall at 0.01% FPR | PR-AUC | ROC-AUC |
  |---|---|---|---|---|
  | V1 | 0.9040 | 0.7601 | 0.9456 | 0.9906 |
  | V1+V2 | 0.8748 | 0.7020 | 0.8947 | 0.9654 |
  | V1+V3 | 0.9589 | 0.9007 | 0.9722 | 0.9970 |
  | V1+V2+V3 | 0.9589 | 0.7596 | 0.9664 | 0.9971 |

- **D-06 outcome (unchanged):** V2's difference is −0.0768 in A, −0.0723 in B and +0.0350 in C (3 of 5 folds; threshold 0.1790). No variant shows a real gain.
- **Exploratory bootstrap over C2 groups (method in D-16), difference vs. V1 [95% interval]:**

  | Comparison | flow | group | fold (too narrow) |
  |---|---|---|---|
  | V1+V2 | −0.086 [−0.312, +0.173] | +0.018 [−0.063, +0.112] | −0.077 [−0.129, +0.008] |
  | V1+V3 | +0.014 [−0.001, +0.049] | +0.015 [−0.000, +0.037] | +0.014 [−0.001, +0.037] |
  | V1+V2+V3 | +0.014 [−0.086, +0.183] | +0.040 [−0.013, +0.124] | +0.017 [−0.038, +0.104] |

  Every interval includes zero. Without the server of `1-u4`, V1+V3 falls to +0.0009 and V1+V2+V3 to −0.0363; neither would be a real gain.
- **Exploratory, capture level (seed-averaged recall):**
  - `1-u4` (Gafgyt): V1 0.000, V1+V3 0.251, V1+V2 0.967, V1+V2+V3 1.000.
  - Fold 0 (Mirai `7-u6_3`, `8-u8_3`, one C2 server): V1 0.999, V1+V2 0.36, V1+V2+V3 0.81. V1+V2 is unstable across seeds (0.012 to 0.616). Cause: `[TBD]`.
  - `6-u8_2` (Kaiji), `25-u9_7` (Xorbot) and `15-u10` (Mirai) stay at or below 0.032 for every feature set. Correcting Xorbot's directions did not make it detectable.
- **Status:** Accepted (2026-12-23).

### D-19 · External test on IoT-23: rules fixed before any score is seen
- **Decision:** Score the saved CC25 models, without retraining, on C2 servers from another dataset. Written on 2026-12-24. The IoT-23 flows were already built and counted, but **no IoT-23 flow has been scored**. The D-12 verdicts do not change, whatever this test shows.
- **Question:** Do the CC25 models detect C2 flows of servers from another dataset, and does the V3 gain appear there too?
- **1. Models and cutoffs:** all 25 saved models (5 rounds × 5 seeds) of V1, V1+V2, V1+V3 and V1+V2+V3. Each model keeps its own 0.1% cutoff from CC25 validation data (D-09). Nothing is tuned on IoT-23.
- **2. Test data:**

  | Part | Source | Size | Measures |
  |---|---|---|---|
  | C2 | IoT-23 captures 34-1, 39-1, 43-1, 49-1 | 3,136 / 946 / 334 / 1,802 flows; 1 / 5 / 1 / 1 servers | recall |
  | Benign, CC25 | three new time blocks: warm-up from 08:35, 15:15 and 21:55, then 10 evaluation minutes each (D-08 design) | `[TBD]` | realised FPR |
  | Benign, IoT-23 | normal-device captures Honeypot-4-1 and 5-1 | about 523 usable flows by Zeek count; final count `[TBD]` | lab check (point 5) |

  - The new CC25 blocks lie in gaps between the ten blocks already used, so no model saw them in training or for its cutoff. They come from the same day and network, so they are not a new benign environment.
  - No IoT-23 C2 server occurs in CC25. Honeypot-7-1 is left out: it has 10 usable flows.
  - Flows labelled benign inside malware captures are not used: they look mostly like scanning.
- **3. Processing:** exporter settings of D-17, then D-05, D-08 warm-up, D-11 and D-13, as for CC25. Only packets to and from the labelled C2 endpoints are read. In 49-1, 194 raw flows start after the labels end; they go to the same C2 server and are kept.
- **4. Main metric:** recall at the 0.1% cutoff, computed per server, averaged over the servers of a capture, then over the **4 captures**, then over the 25 models. Captures count equally because 34-1 has half of all flows and 39-1 has five of the eight servers. Always reported next to it: recall per server and per capture, the flow-weighted recall, and the spread across models.
- **5. How results are read:**

  | Question | Yes | No | Otherwise |
  |---|---|---|---|
  | Does a feature set transfer? | recall at least 50% on at least 3 of 4 captures | recall at least 50% on at most 1 capture | partly |
  | Does the V3 gain transfer (V1+V3 vs. V1)? | main metric rises by more than 1 point, and recall rises on at least 3 of 4 captures | main metric does not rise | inconclusive |

  - V1+V2 and V1+V2+V3 vs. V1 are read the same way, as secondary comparisons.
  - If V1 is already above 99% on a capture, that capture cannot show a gain; this is stated with the result.
  - **Lab check:** if a feature set flags more than 5% of the IoT-23 normal-device flows, its recall is reported as **possibly caused by the lab environment** and "transfers" is not claimed.
  - **Alarm check:** if the realised FPR on the new CC25 blocks exceeds 0.2% (twice the target), recall is not described as "at 0.1% FPR".
  - The 50%, 1-point, 5% and 0.2% limits are judgement calls, not derived from data. They are fixed here so they cannot be chosen after the fact.
- **6. Not done:** no combined PR-AUC or ROC-AUC as a headline (C2 and most benign flows come from different networks, so it would partly measure dataset differences), and no significance claim from 4 captures.
- **Threats:** few servers; many flows are dependent (in 49-1, one connection gives 490 raw flows); IoT-23 is from 2018–2019 and from another network, so a drop cannot be assigned to new servers alone. In both datasets the botnet flows come from a lab, while CC25's benign flows come from a provider network. The normal-device flows come from two devices, so they can reveal a large problem but not give a precise FPR.
- **Status:** Accepted (2026-12-24), before any IoT-23 score was computed.

### D-20 · Results of the external test on IoT-23
- **Decision:** These are the results of the D-19 test, read by its rules. No rule, cutoff or model was changed after scoring. The D-18 verdicts on CC25 stand; claims about generalisation must cite this entry.
- **Evidence:** `src/c2_detection/evaluation/external.py`; `results/v2/external_iot23.csv` (100 saved models × 13 groups). Control: the scoring function reproduces the saved CC25 recall and realised FPR exactly for four models, one per feature set.
- **Final test sizes:** 6,218 C2 flows (8 servers, 4 captures); 1,782,040 CC25 benign flows from the three new blocks; 3,523 normal-device flows (4-1: 2,593; 5-1: 930). The device count is higher than the 523 in D-19 because ipfixprobe cuts long quiet connections into many flows.
- **Results at the frozen 0.1% cutoffs (mean over 25 models):**

  | Feature set | Main metric | Range over models | 34-1 | 39-1 | 43-1 | 49-1 | FPR, new CC25 blocks | Normal devices flagged |
  |---|---|---|---|---|---|---|---|---|
  | V1 | 9.3% | 1.7–13.5% | 0.4% | 2.7% | 13.0% | 21.0% | 0.074% | 0.7% |
  | V1+V2 | 23.8% | 6.2–37.7% | 0.7% | 5.0% | 43.3% | 46.4% | 0.081% | 0.5% |
  | V1+V3 | 9.7% | 1.3–25.9% | 4.3% | 4.8% | 17.5% | 12.2% | 0.088% | 25.7% |
  | V1+V2+V3 | 47.6% | 22.0–59.2% | 15.6% | 14.0% | 85.6% | 75.3% | 0.101% | 32.1% |

  Flow-weighted recall: 7.3% / 16.7% / 7.2% / 35.9%.
- **Verdicts (D-19 point 5):**

  | Question | V1 | V1+V2 | V1+V3 | V1+V2+V3 |
  |---|---|---|---|---|
  | Transfers? | no (0 of 4 captures) | no (0 of 4) | no (0 of 4) | partly (2 of 4) |
  | Gain over V1 | – | **yes**: +14.6 points, 4 of 4 (secondary) | **inconclusive**: +0.4 points, 3 of 4 | **yes**: +38.4 points, 4 of 4 (secondary) |
  | Lab check (limit 5%) | passed | passed | **failed** | **failed** |
  | Alarm check (limit 0.2%) | passed | passed | passed | passed |

  - Because V1+V2+V3 fails the lab check, its recall and its gain are reported as possibly caused by the lab environment.
- **Exploratory, after seeing the results:**
  - **Where V3's device alarms come from:** almost all V1+V3 alarms on 4-1 belong to one device talking to one server (`104.155.18.91:443`; 2,451 flows, 36.6% flagged). These are small packets about every 30 seconds. V3 seems to react to small, regular, repeated contact, which normal devices also produce. This suggests a limit of V3 itself rather than a general "lab" effect, but one device cannot prove it.
  - **5-1 alone** is below 5% for every feature set (at most 4.1%). The rule uses both devices pooled, so the verdict stays "failed".
  - **Why recall drops (hypothesis):** CC25 botnet flows are very uniform: median 2 packets each way and a byte spread (`bytes_std`) of 2.5. In IoT-23 the median spread is 169 to 273 bytes, and 67–100% of the C2 flows lie outside the central 98% of CC25 botnet values.
  - **39-1 (IRCBot):** recall is at most 2.4% on four of its five servers for every feature set.
- **Consequences:** the CC25 recall of 82–92% must not be presented as expected performance on other networks. The CC25 finding "V3 is the consistent addition, V2 gives no clear gain" is not reproduced here: V2 helps and V3 alone does not. V3's false alarms on regular benign devices need testing on more devices before V3 is recommended.
- **Threats:** as in D-19. Four captures and two devices support no significance claim; new servers, older malware and a different network cannot be separated.
- **Status:** Accepted (2026-12-24).

### D-21 · Project layout: Cookiecutter Data Science
- **Decision:** The repository follows the [Cookiecutter Data Science](https://cookiecutter-data-science.drivendata.org/) layout. This is a move only: no method, setting or result changes.
- **Why:** it was unclear where training, prediction and feature code lived, and models were stored inside `data/`.
- **Adaptation:** the template's `dataset.py` and `features.py` are folders here, because each step has several files. `evaluation/` is added. The source folder is called `src/` (imported as `src`) instead of the project name.
- **Paths in entries D-01 to D-20 are the old ones** (accepted entries are not rewritten). Old to new:

  | Old | New |
  |---|---|
  | `src/c2_detection/data/` (`prepare.py`) | `src/dataset/` (`cc25.py`) |
  | `src/c2_detection/models/run.py` | `src/modeling/train.py`; scoring in `modeling/predict.py`; reading runs in `evaluation/runs.py` |
  | `src/c2_detection/evaluation/external.py`, `folds.py` | `src/evaluation/external_test.py`, `src/dataset/folds.py` |
  | `scripts/check_exporter_cc25.py`, `iot23_*.py`, `benign_time_profile.py` | `src/dataset/` |
  | `scripts/cells.py`, `notebooks/c2_pipeline.ipynb` | `notebooks/original_pipeline/` |
  | `results/v2/`; other files in `results/` | `reports/results/`; `reports/original_pipeline/` |
  | `data/v2/models/`, `data/v2/scores/`, `data/v2/pre_d17/` | `models/lightgbm/`, `models/predictions/`, `models/archive/pre_d17/` |
  | `data/v2/flows.parquet`; `features.parquet` | `data/interim/cc25/`; `data/processed/cc25/` |
  | `data/ip-flow-data/`, `data/iot23/` | `data/raw/`, `data/interim/`, `data/processed/` (by stage) |
  | `docs/data_dictionary.md`, `docs/problem_framing.md` | `references/` |

- **Status:** Accepted (2026-12-24).

### D-22 · RQ2 rerun (delay, cost, evasion): rules fixed before any score is seen
- **Decision:** Repeat the three RQ2 experiments on the corrected pipeline with the saved models and their frozen 0.1% cutoffs. No training, no tuning. Written on 2026-12-24, after D-18, D-20 and the old RQ2 results were known, but **before any corrected RQ2 score was computed**.
- **Why the old RQ2 results are not used** (`reports/original_pipeline/rq2_*.csv`): they contain the direction error (D-17), cutoffs chosen on the test fold (D-09), one-sided and non-TCP flows (D-05, D-11) and the short benign block (D-08). For V1+V2 the "clean" recall (0.761) also differed from the saved recall (0.888), so that experiment did not reproduce its own baseline.
- **Models:** V1, V1+V2, V1+V3, V1+V2+V3; 5 rounds × 5 seeds; each model scores only the C2 groups of its own test fold.
- **Control that must pass first:** the clean condition, rebuilt from `flows.parquet` through the same code as the attacked conditions, must reproduce the saved recall of all 100 runs exactly.
- **1. Delay:**
  - Main measure: time from the start of a capture's first flow to the **end** of the first flow that raises an alarm, per capture and model. A flow can only be scored when it has ended; the exporter may add up to 30 s (inactive timeout, D-17), which is not included.
  - All botnet flows are scored, warm-up included. They were never used for training, and V3 then has only the history a newly started detector would have.
  - Reported per feature set: median over the 32 captures (a capture without alarm counts as infinite), and captures alarmed within 1, 5, 15 and 60 minutes and at all; mean over seeds. Exploratory: recall by time since capture start, captures weighted equally.
- **2. Cost:**
  - Extraction time per view and scoring time per feature set, one thread, median of 5 repeats, on one benign block (`b1425_afternoon`).
  - State: largest number of simultaneously open flows and largest number of flows and host pairs inside a 15-minute look-back in that block, on all TCP flows (a live sensor cannot know in advance which flows stay one-sided). Bytes are a lower bound from field sizes, not measured memory.
- **3. Evasion:** only botnet flows change; benign flows and cutoffs do not.

  | Condition | Change to every botnet flow |
  |---|---|
  | `pad64`, `pad256` | each listed data packet grows by a random 0–64 or 0–256 bytes, up to 1,460; `BYTES` grows by the same amount |
  | `jitter20`, `jitter50` | each gap between consecutive flows of a host pair, and each gap between data packets, is multiplied by a random factor in 1 ± 0.2 or 1 ± 0.5 |
  | `pad256+jitter50` | both |

  - Each model seed uses its own random draw. Warm-up flows are changed too.
  - The jitter keeps the average contact rate, so it tests regularity, not slower beaconing. The old test shifted each flow start by 0–30 s independently.
  - **Reading, on mean recall over folds and seeds:** a feature set is **robust** to a condition if it keeps at least 90% of its clean recall, **fragile** if it keeps less than 50%, otherwise **weakened**. The limits are judgement calls fixed here. The lowest fold is always reported next to the mean.
- **Threats:** the attacks are simulated on flow records, not run by real malware; the attacker does not adapt to the model; packets beyond the 30 listed per flow are not padded (0.4% of botnet flows reach 30); connections are not re-cut by the exporter's timeouts after jitter. The TLS part of RQ2 stays out of scope (D-02).
- **Status:** Accepted (2026-12-24), before any corrected RQ2 score was computed.

### D-23 · Results of the RQ2 rerun
- **Decision:** These results replace the RQ2 results of the original pipeline (`reports/original_pipeline/rq2_*.csv`), which must not be cited. No rule of D-22 was changed after scoring.
- **Evidence:** `src/evaluation/rq2.py`; `reports/results/rq2_*`. **Control passed:** the clean condition reproduces the saved recall of all 100 runs exactly, also when the flows pass through both attack functions at strength zero.
- **1. Delay (mean over seeds, 32 captures):**

  | Feature set | Median time to first alarm | ≤ 1 min | ≤ 5 min | ≤ 15 min | ≤ 60 min | Ever |
  |---|---|---|---|---|---|---|
  | V1 | 2.2 s | 26.4 | 27.0 | 27.0 | 28.0 | 29.8 |
  | V1+V2 | 3.9 s | 27.2 | 27.8 | 28.2 | 29.6 | 31.0 |
  | V1+V3 | 5.5 s | 26.0 | 27.2 | 29.0 | 30.0 | 32.0 |
  | V1+V2+V3 | 9.7 s | 25.0 | 28.4 | 29.0 | 30.6 | 32.0 |

  - Most captures raise an alarm within a minute for every feature set. V3 does not have to wait for its 15-minute look-back to fill.
  - "Ever" is weak evidence: on `15-u10` and `6-u8_2` recall is at most 2.7%, so first alarms there (minutes to days) may be chance.
  - Exploratory: in the first minute of a capture, recall is 0.753 for V1 and 0.689 for V1+V3; between 1 and 5 minutes it is 0.895 and 0.928 (captures weighted equally).
- **2. Cost (Apple M5, one thread, batch code):**

  | | V1 | V2 | V3 |
  |---|---|---|---|
  | Extraction, µs per flow | 0.007 | 3.1 | 2.4 |
  | State at peak, lower bound | 3.9 MB | + 10.3 MB | + 41.3 MB |

  - Peak state in the block: 93,803 open flows; 2,376,473 flows and 413,391 host pairs inside the look-back. Open flows are undercounted because flows that began before the block are missing.
  - Scoring takes 5.8–7.9 µs per flow for every feature set, more than extracting any view. Its order (V1 slowest) reflects the fitted trees, not the views.
- **3. Evasion (recall at the frozen 0.1% cutoff, mean over folds and seeds; share of clean recall kept in brackets):**

  | Condition | V1 | V1+V2 | V1+V3 | V1+V2+V3 |
  |---|---|---|---|---|
  | clean | 0.902 | 0.825 | 0.916 | 0.918 |
  | `pad64` | 0.427 (47%) fragile | 0.339 (41%) fragile | 0.738 (81%) weakened | 0.590 (64%) weakened |
  | `pad256` | 0.308 (34%) fragile | 0.183 (22%) fragile | 0.553 (60%) weakened | 0.288 (31%) fragile |
  | `jitter20` | 0.902 (100%) robust | 0.825 (100%) robust | 0.952 (104%) robust | 0.918 (100%) robust |
  | `jitter50` | 0.902 (100%) robust | 0.818 (99%) robust | 0.953 (104%) robust | 0.918 (100%) robust |
  | `pad256+jitter50` | 0.313 (35%) fragile | 0.172 (21%) fragile | 0.562 (61%) weakened | 0.287 (31%) fragile |

  Lowest fold:

  | Condition | V1 | V1+V2 | V1+V3 | V1+V2+V3 |
  |---|---|---|---|---|
  | clean | 0.737 | 0.356 | 0.784 | 0.785 |
  | `pad64` | 0.142 | 0.201 | 0.456 | 0.321 |
  | `pad256` | 0.073 | 0.080 | 0.141 | 0.096 |
  | `jitter20` | 0.737 | 0.356 | 0.784 | 0.785 |
  | `jitter50` | 0.737 | 0.356 | 0.783 | 0.785 |
  | `pad256+jitter50` | 0.073 | 0.082 | 0.141 | 0.096 |

  - Padding is the serious attack. CC25 bot packets are tiny (median 2 bytes of data), so even 0–64 random bytes move them far from the training data.
  - V1+V3 has the highest recall under padding, and beats V1 in all 5 folds at both strengths.
  - Jitter with an unchanged average rate does not hide the bots. This does not cover long sleeps or slower beaconing.
- **Exploratory, after seeing the results (seed 0):**
  - V3's advantage under padding does **not** depend on `1-u4`: without it, V1 vs. V1+V3 is 0.442 vs. 0.743 (`pad64`) and 0.320 vs. 0.549 (`pad256`). V1+V3 is better on 25 and 23 of the 27 C2 groups. In the clean condition it is better on 7 and worse on 4.
  - The rise of V1+V3 under jitter comes from fold 4 (0.800 to 0.980–0.986), the fold with `1-u4`. Cause: `[TBD]`.
- **Consequences:** V3's clearest benefit on CC25 is robustness to padding, not clean recall. Its costs are the most memory of the three views and the false alarms on normal IoT devices (D-20). Because evasion was a secondary measure (D-12), this is a finding to confirm on other data, not a D-12 verdict.
- **Threats:** as in D-22. One machine and one benign block for cost; batch code, not a streaming detector.
- **Status:** Accepted (2026-12-24).

---

## Decisions still to document
- Why these specific V1 (13), V2 (24) and V3 (7) features.
- V2 uses the first N = 10 data packets: why 10.
- V3 look-back of 900 s: why this window.
- TCP flags kept in V1; result of the `V1-noflags` ablation.
