"""Policy comparison with common random numbers, paired CIs, and one-at-a-time sensitivity.

Every policy in a replication sees the same uploads, advertiser decisions, handling times, holds and
informal checks (CRN); only the reviewer shifts (and sitting pattern for P5) change.
Run: python src/experiments.py  ->  results/results.json, results/run_log.txt
"""
import json
import time

import numpy as np
from scipy import stats

import config as C
import sim

KEYS = ["within_sla", "within_24h", "mean_h", "p90_h", "within_sla_conti", "within_sla_final",
        "within_sla_offhours", "within_sla_office", "conti_median_h", "internal_wait_p50", "internal_wait_p90",
        "monday_backlog", "utilisation", "informal_item_share", "paid_hours_per_week", "n", "undecided"]
SENSITIVITY = {
    "base (calibrated)": {},
    "volume x1.5": dict(volume=1.5),
    "volume x2": dict(volume=2.0),
    "review 3.5 min (click time only)": dict(effort=0.1),
    "review 52 min (x1.5)": dict(effort=1.5),
    "company hold estimate (32%, 2.75 d)": dict(**C.COMPANY_HOLD),
    "no informal checks": dict(informal=False),
    "sittings half as often": dict(gap_mean_h=None),      # filled with 2 x calibrated gap
    "fewer holds (-50%)": dict(hold_p=None, hold_p_final=None),
    "advertiser 50% slower": dict(adv_delay=1.5),
    "volume x2 + review x1.5": dict(volume=2.0, effort=1.5),
}


THRESH_EFFORT = [0.5, 1.0, 1.5]          # x 35 min
THRESH_VOLUME = [1.0, 1.25, 1.5, 1.75, 2.0, 2.5]


def params_for(base, change):
    kw = dict(base)
    for k, v in change.items():
        if v is None and k == "gap_mean_h":
            v = base["gap_mean_h"] * 2
        if v is None and k in ("hold_p", "hold_p_final"):
            v = base[k] * 0.5
        kw[k] = v
    return sim.Params(**kw)


def run_policies(inp, params, policies, reps, seed):
    seeds = [int(s.generate_state(1)[0]) for s in np.random.SeedSequence(seed).spawn(reps)]
    out = {p: [] for p in policies}
    for s in seeds:
        for p in policies:
            ups, st, win = sim.simulate(inp, C.POLICIES[p], params, s, C.WARMUP_WEEKS, C.MEASURE_WEEKS, C.DRAIN_WEEKS)
            m = sim.measures(ups, st, win, C.SLA_HOURS)
            out[p].append({k: m[k] for k in KEYS})
    return out


def ci(x):
    x = np.asarray(x, dtype=float)
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x)) if len(x) > 1 else np.nan
    return float(x.mean()), float(h)


def summarise(raw, base="B0"):
    summ = {}
    for p, rows in raw.items():
        s = {}
        for k in KEYS:
            mean, hw = ci([r[k] for r in rows])
            d_mean, d_hw = ci([r[k] - b[k] for r, b in zip(rows, raw[base])])
            s[k] = dict(mean=mean, hw=hw, diff=d_mean, diff_hw=d_hw)
        summ[p] = s
    return summ


def main():
    t0 = time.time()
    inp = json.loads((C.RESULTS / "inputs.json").read_text())
    cal = json.loads((C.RESULTS / "calibration.json").read_text())["best"]
    pols = list(C.POLICIES)
    log = [f"calibrated params {cal}", f"runs: warm-up {C.WARMUP_WEEKS} wk, measure {C.MEASURE_WEEKS} wk, "
           f"drain {C.DRAIN_WEEKS} wk, {C.REPS} replications, seed {C.SEED}"]

    raw = run_policies(inp, sim.Params(**cal), pols, C.REPS, C.SEED)
    main_summary = summarise(raw)
    log.append("\nPolicy comparison (mean ± 95% half-width; diff vs B0 paired)")
    for p in pols:
        s = main_summary[p]
        log.append(f"{p:4s} {C.POLICIES[p]['label']:38s} 48h {s['within_sla']['mean']:.3f}±{s['within_sla']['hw']:.3f} "
                   f"(Δ {s['within_sla']['diff']:+.3f}±{s['within_sla']['diff_hw']:.3f})  24h {s['within_24h']['mean']:.3f} "
                   f"(Δ {s['within_24h']['diff']:+.3f}±{s['within_24h']['diff_hw']:.3f})  mean {s['mean_h']['mean']:.1f} h  "
                   f"p90 {s['p90_h']['mean']:.1f} h  off-hrs48 {s['within_sla_offhours']['mean']:.3f}  "
                   f"Mon backlog {s['monday_backlog']['mean']:.1f}  paid {s['paid_hours_per_week']['mean']:.0f} h  "
                   f"undecided {s['undecided']['mean']:.1f}")

    sens = {}
    log.append("\nSensitivity (48 h share; Δ vs B0 within scenario)")
    for name, change in SENSITIVITY.items():
        if name == "base (calibrated)":
            sens[name] = main_summary
            continue
        r = run_policies(inp, params_for(cal, change), pols, C.REPS, C.SEED)
        sens[name] = summarise(r)
        line = " ".join(f"{p}:{sens[name][p]['within_sla']['mean']:.3f}({sens[name][p]['within_sla']['diff']:+.3f})" for p in pols)
        log.append(f"{name:24s} {line}")

    # Threshold: at what volume does a third weekday reviewer beat moving B to Wed-Sun, for a given effort?
    thr = []
    log.append("\nThreshold scan (15 reps): 48 h share, P3 vs REF")
    for effort in THRESH_EFFORT:
        for vol in THRESH_VOLUME:
            r = run_policies(inp, params_for(cal, dict(volume=vol, effort=effort)), ["B0", "P3", "REF"], 15, C.SEED + 7)
            s = summarise(r)
            d, hw = ci([a["within_sla"] - b["within_sla"] for a, b in zip(r["REF"], r["P3"])])
            thr.append(dict(effort=effort, volume=vol, B0=s["B0"]["within_sla"]["mean"], P3=s["P3"]["within_sla"]["mean"],
                            REF=s["REF"]["within_sla"]["mean"], ref_minus_p3=d, ref_minus_p3_hw=hw,
                            util_B0=s["B0"]["utilisation"]["mean"]))
            log.append(f"effort x{effort:<3} volume x{vol:<4} B0 {thr[-1]['B0']:.3f} P3 {thr[-1]['P3']:.3f} REF {thr[-1]['REF']:.3f} "
                       f"REF-P3 {d:+.3f}±{hw:.3f}  util B0 {thr[-1]['util_B0']:.2f}")

    out = dict(params=cal, policies={p: C.POLICIES[p]["label"] for p in pols}, summary=main_summary,
               sensitivity=sens, thresholds=thr, raw=raw, settings=dict(warmup=C.WARMUP_WEEKS, measure=C.MEASURE_WEEKS,
                                                       drain=C.DRAIN_WEEKS, reps=C.REPS, seed=C.SEED))
    (C.RESULTS / "results.json").write_text(json.dumps(out, indent=1))
    log.append(f"\nelapsed {time.time() - t0:.0f} s")
    (C.RESULTS / "run_log.txt").write_text("\n".join(log))
    print("\n".join(log))


if __name__ == "__main__":
    main()
