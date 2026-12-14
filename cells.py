# %% CELL 0 — setup (run first after any restart)
import os, glob, time, io
import numpy as np, pandas as pd, lightgbm as lgb, joblib

feats = pd.read_parquet("features_v123.parquet").astype("float32")
meta  = pd.read_parquet("meta.parquet")
fold  = pd.read_parquet("fold.parquet")["fold"]
oof   = pd.read_parquet("oof_scores.parquet")
y = meta["label"].values

cols = list(feats.columns)
c1, c2, c3 = cols[:13], cols[13:37], cols[37:]
sets = {"V1": c1, "V1+V2": c1 + c2, "V1+V3": c1 + c3, "V1+V2+V3": c1 + c2 + c3}

N = 10       # first payload packets used by V2
W = "900s"   # V3 look-back

def clean(df):
    df = df.copy()
    df.columns = [c.split()[-1] for c in df.columns]
    df["TIME_FIRST"] = pd.to_datetime(df["TIME_FIRST"])
    df["TIME_LAST"] = pd.to_datetime(df["TIME_LAST"])
    return df

def parse_list(s):
    s = str(s).strip("[]")
    return s.split("|") if s else []

def to_int(x):
    x = x.strip()
    while x.startswith("--"):
        x = x[1:]
    return int(x)

def to_times(T):
    vals = parse_list(T)
    try:
        return np.array(vals, dtype="datetime64[us]")
    except Exception:
        return pd.to_datetime(vals, format="ISO8601", errors="coerce").values

def view1(df):
    f = pd.DataFrame(index=df.index)
    f["duration"]   = (df["TIME_LAST"] - df["TIME_FIRST"]).dt.total_seconds()
    f["pkts"]       = df["PACKETS"];  f["pkts_rev"]  = df["PACKETS_REV"]
    f["bytes"]      = df["BYTES"];    f["bytes_rev"] = df["BYTES_REV"]
    f["byte_ratio"] = df["BYTES"] / (df["BYTES_REV"] + 1)
    f["pkt_ratio"]  = df["PACKETS"] / (df["PACKETS_REV"] + 1)
    f["mean_pkt"]   = df["BYTES"] / df["PACKETS"].clip(lower=1)
    f["mean_pkt_rev"] = df["BYTES_REV"] / df["PACKETS_REV"].clip(lower=1)
    f["bytes_per_s"] = (df["BYTES"] + df["BYTES_REV"]) / (f["duration"] + 1e-3)
    f["protocol"]   = df["PROTOCOL"]
    f["tcp_flags"]  = df["TCP_FLAGS"]; f["tcp_flags_rev"] = df["TCP_FLAGS_REV"]
    return f

def view2(df):
    rows = []
    for L, D, T in zip(df["PPI_PKT_LENGTHS"], df["PPI_PKT_DIRECTIONS"], df["PPI_PKT_TIMES"]):
        lens = [to_int(x) for x in parse_list(L)]
        dirs = [to_int(x) for x in parse_list(D)]
        ts = to_times(T); ts = ts[~pd.isna(ts)]
        iats = (np.diff(ts).astype("timedelta64[us]").astype(float) / 1e6) if len(ts) > 1 else np.array([])
        signed = [l * d for l, d in zip(lens, dirs)]
        r = {f"len_{i}": (signed[i] if i < len(signed) else 0) for i in range(N)}
        r.update({f"iat_{i}": (iats[i] if i < len(iats) else 0) for i in range(N - 1)})
        r["ppi_count"]   = len(lens)
        r["len_mean"]    = np.mean(lens) if lens else 0
        r["len_std"]     = np.std(lens) if lens else 0
        r["dir_changes"] = int(np.sum(np.diff(dirs) != 0)) if len(dirs) > 1 else 0
        r["iat_mean"]    = iats.mean() if len(iats) else 0
        rows.append(r)
    return pd.DataFrame(rows, index=df.index)

def view3(df):
    keys = ["SRC_IP", "DST_IP"]
    d = df[keys + ["TIME_FIRST", "BYTES"]].copy()
    d = d.sort_values(keys + ["TIME_FIRST"], kind="mergesort")
    d["t"] = (d["TIME_FIRST"] - pd.Timestamp(0)).dt.total_seconds()
    d["one"] = 1
    d["gap"] = d.groupby(keys, sort=False)["t"].diff()
    d.loc[d["gap"] > 900, "gap"] = np.nan
    def roll(col, how, win=W, minp=1):
        r = (d.groupby(keys, sort=False)
               .rolling(win, on="TIME_FIRST", min_periods=minp)[col].agg(how))
        assert len(r) == len(d)
        return pd.Series(r.values, index=d.index)
    v = pd.DataFrame(index=d.index)
    v["gap_prev"]  = d["gap"].fillna(-1)
    v["gap_mean"]  = roll("gap", "mean").fillna(-1)
    v["gap_std"]   = roll("gap", "std", minp=2).fillna(-1)
    v["gap_cv"]    = (v["gap_std"] / v["gap_mean"].where(v["gap_mean"] > 0)).fillna(-1)
    v["bytes_std"] = roll("BYTES", "std", minp=2).fillna(-1)
    v["n_5min"]    = roll("one", "sum", win="300s")
    v["n_15min"]   = roll("one", "sum")
    return v.reindex(df.index)

def all_views(df):
    return pd.concat([view1(df), view2(df), view3(df)], axis=1)[cols].astype("float32")

print("setup ok:", feats.shape, "| folds:", fold.nunique())


# %% CELL 1 — RQ2a: observation latency per view (fast, uses saved features)
ftime = feats[[f"iat_{i}" for i in range(N - 1)]].clip(lower=0).sum(axis=1)   # time to 10th payload packet (or last)
lat = pd.DataFrame({
    "V1: flow duration (s)":           feats["duration"],
    "V2: time to first 10 pkts (s)":   ftime,
    "V3: gap to previous flow (s)":    feats["gap_prev"].where(feats["gap_prev"] >= 0),
})
lbl = meta["label"].map({0: "benign", 1: "botnet"})
lat_tab = pd.concat([lat.groupby(lbl).median().T.add_suffix(" median"),
                     lat.groupby(lbl).quantile(0.9).T.add_suffix(" p90")], axis=1).round(2)
print("Share of flows with >=1 earlier flow of the same pair in 15 min (V3 has history):")
print((feats["n_15min"] > 1).groupby(meta["label"]).mean().round(3))
lat_tab


# %% CELL 2 — RQ2a: time to first alert per capture (uses saved out-of-fold scores)
t_end = meta["TIME_FIRST"] + pd.to_timedelta(feats["duration"].astype("float64"), unit="s")
bot = meta.label == 1
res = []
for name in oof.columns:
    if name == "V1-noflags":
        continue
    for cap, g in meta[bot].groupby("capture"):
        k = fold[g.index[0]]
        thr = oof.loc[(meta.label == 0) & (fold == k), name].quantile(0.999)
        hit = g.index[oof.loc[g.index, name] > thr]
        start = g["TIME_FIRST"].min()
        ttfa = (t_end[hit].min() - start).total_seconds() if len(hit) else np.nan
        res.append({"set": name, "capture": cap, "ttfa_s": ttfa})
ttfa = pd.DataFrame(res)
ttfa_tab = ttfa.groupby("set")["ttfa_s"].agg(
    median_s="median", p90_s=lambda s: s.quantile(.9), never_alerted=lambda s: s.isna().sum()).round(1)
ttfa.to_csv("rq2_time_to_first_alert.csv", index=False)
ttfa_tab


# %% CELL 3 — RQ2b: extraction cost per view (on 200k benign flows)
ben_raw = clean(pd.read_csv("benign_block_2M.csv", nrows=200_000))
cost = []
for vname, fn in [("V1", view1), ("V2", view2), ("V3", view3)]:
    t0 = time.perf_counter(); out = fn(ben_raw); dt = time.perf_counter() - t0
    cost.append({"view": vname, "features": out.shape[1],
                 "sec_per_100k_flows": round(dt / len(ben_raw) * 1e5, 2),
                 "feature_bytes_per_flow": out.shape[1] * 4})
cost = pd.DataFrame(cost)

# state a live detector must keep
b = ben_raw.sort_values("TIME_FIRST")
win = b[b["TIME_FIRST"] <= b["TIME_FIRST"].min() + pd.Timedelta("15min")]
print("V2 state: per open flow, up to", N, "x (length, direction, timestamp)")
print("V3 state: distinct IP pairs seen in first 15 min of benign traffic:",
      win.groupby(["SRC_IP", "DST_IP"]).ngroups, "out of", len(win), "flows")
cost.to_csv("rq2_extraction_cost.csv", index=False)
cost


# %% CELL 4 — train and save one model per fold and feature set (~25 min, resumable)
os.makedirs("models", exist_ok=True)
for name, cs in sets.items():
    for k in range(5):
        path = f"models/{name}_fold{k}.joblib"
        if os.path.exists(path):
            continue
        tr = (fold != k).values
        m = lgb.LGBMClassifier(n_estimators=300, learning_rate=0.05, num_leaves=63, verbose=-1)
        m.fit(feats.loc[tr, cs], y[tr])
        joblib.dump(m, path)
    print(name, "saved")


# %% CELL 5 — build clean and perturbed botnet flows from the raw files
rng = np.random.default_rng(42)
PAD_MAX = 256      # attacker pads each payload packet with 0-256 random bytes
JITTER_S = 30      # attacker delays each flow start by 0-30 s
IAT_SCALE = 1.5    # attacker stretches inter-packet gaps by up to x1.5

files = sorted(f for f in glob.glob("botnet/**/*", recursive=True)
               if os.path.isfile(f) and not os.path.basename(f).startswith("._"))
parts = []
for f in files:
    d0 = pd.read_csv(f); d0["capture"] = os.path.normpath(f).split(os.sep)[1]; parts.append(d0)
bot_raw = clean(pd.concat(parts, ignore_index=True))
print("botnet flows:", len(bot_raw))

def join(vals):
    return "[" + "|".join(vals) + "]"

def pad(df):
    df = df.copy()
    new_L, add_f, add_r = [], [], []
    for L, D in zip(df["PPI_PKT_LENGTHS"], df["PPI_PKT_DIRECTIONS"]):
        lens = [to_int(x) for x in parse_list(L)]
        dirs = [to_int(x) for x in parse_list(D)]
        p = rng.integers(0, PAD_MAX + 1, size=len(lens))
        new_L.append(join([str(l + q) for l, q in zip(lens, p)]))
        add_f.append(int(sum(q for q, d in zip(p, dirs) if d > 0)))
        add_r.append(int(sum(q for q, d in zip(p, dirs) if d < 0)))
    df["PPI_PKT_LENGTHS"] = new_L
    df["BYTES"] = df["BYTES"] + np.array(add_f)
    df["BYTES_REV"] = df["BYTES_REV"] + np.array(add_r)
    return df

def jitter(df):
    df = df.copy()
    shift = pd.to_timedelta(rng.uniform(0, JITTER_S, len(df)), unit="s")
    new_T, new_last = [], []
    for T, first, last in zip(df["PPI_PKT_TIMES"], df["TIME_FIRST"], df["TIME_LAST"]):
        ts = to_times(T)
        dur = (last - first).total_seconds()
        if len(ts) > 1:
            iat = np.diff(ts).astype("timedelta64[us]").astype(float) * rng.uniform(1, IAT_SCALE, len(ts) - 1)
            ts = ts[0] + np.concatenate([[0], np.cumsum(iat)]).astype("timedelta64[us]")
            dur = max(dur, (ts[-1] - ts[0]).astype("timedelta64[us]").astype(float) / 1e6)
        new_T.append(ts); new_last.append(dur)
    df["TIME_FIRST"] = df["TIME_FIRST"] + shift
    df["TIME_LAST"] = df["TIME_FIRST"] + pd.to_timedelta(new_last, unit="s")
    df["PPI_PKT_TIMES"] = [join(np.datetime_as_string(t + np.timedelta64(int(s.total_seconds() * 1e6), "us"), unit="us"))
                           if len(t) else "[]" for t, s in zip(new_T, shift)]
    return df

variants = {"clean": bot_raw, "padding": pad(bot_raw), "jitter": jitter(bot_raw)}
variants["padding+jitter"] = jitter(variants["padding"])
vfeats = {}
for vname, df in variants.items():
    vfeats[vname] = all_views(df)
    print(vname, "features built")

cap2fold = meta[meta.label == 1].assign(f=fold).groupby("capture")["f"].first()
bot_fold = bot_raw["capture"].map(cap2fold).values
print("unmapped captures:", int(pd.isna(bot_fold).sum()))


# %% CELL 6 — RQ2c: recall at 0.1% FPR under evasion
out = []
for name, cs in sets.items():
    row = {"set": name}
    thr = {}
    for k in range(5):
        m = joblib.load(f"models/{name}_fold{k}.joblib")
        ben_k = ((meta.label == 0) & (fold == k)).values
        thr[k] = np.quantile(m.predict_proba(feats.loc[ben_k, cs])[:, 1], 0.999)
        for vname, vf in vfeats.items():
            sel = bot_fold == k
            s = m.predict_proba(vf.loc[sel, cs])[:, 1]
            row.setdefault(vname, []).append((s > thr[k]).sum())
    n = len(bot_raw)
    for vname in vfeats:
        row[vname] = round(sum(row[vname]) / n, 3)
    out.append(row)
evasion = pd.DataFrame(out).set_index("set")

# sanity check: "clean" should be close to the recall from the saved out-of-fold scores
ref = {}
for name in sets:
    hits = 0
    for k in range(5):
        thr_k = oof.loc[((meta.label == 0) & (fold == k)).values, name].quantile(0.999)
        hits += (oof.loc[((meta.label == 1) & (fold == k)).values, name] > thr_k).sum()
    ref[name] = round(hits / (meta.label == 1).sum(), 3)
evasion.insert(0, "saved_oof (check)", pd.Series(ref))
evasion.to_csv("rq2_evasion.csv")
evasion
