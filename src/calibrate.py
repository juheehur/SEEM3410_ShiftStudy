"""Calibrate the unobserved reviewer behaviour, then validate the baseline and choose the warm-up.

Reviewer time per upload is fixed at the company's figure (C.REVIEW_MIN = 35 min).
Calibrated (grid search, current policy B0): mean gap between sittings on shift, share of conti and
of final uploads put on hold, mean hold time (exponential). Targets: quantiles (p25, p50, p75, p90) of
the observed upload-to-Manjeso decision time for conti and for final uploads (normal sample: no bulk
confirms, 1 min to 14 days, no holidays). The time-of-day split of decisions is kept for validation.
Validation (not used in fitting): conti stage-decision time (within 24 h / 48 h, median, p90),
who decides first, and the evening / weekend share of Manjeso decisions.
Run: python src/calibrate.py  ->  results/calibration.json
"""
import itertools
import json

import numpy as np

import config as C
import sim

# With 35 min per upload the gap converges to its lower end (reviewers effectively watch the queue all
# shift); 0.1 h is kept as the near-continuous limit.
GRID = dict(gap_mean_h=[0.1, 0.5, 1, 2], hold_p=[0.5, 0.6, 0.7, 0.8], hold_p_final=[0.05, 0.15, 0.25, 0.35],
            hold_mean_h=[36, 48, 60, 72], hold_shape=[1])
CAL_WEEKS = (2, 12, 4)


def run(inp, params, reps, seed, weeks=CAL_WEEKS, policy="B0"):
    seeds = np.random.SeedSequence(seed).spawn(reps)
    rows = []
    for s in seeds:
        rs = int(s.generate_state(1)[0])
        ups, st, win = sim.simulate(inp, C.POLICIES[policy], params, rs, *weeks)
        rows.append(sim.measures(ups, st, win, C.SLA_HOURS))
    return rows


def mean_of(rows):
    return {k: float(np.nanmean([r[k] for r in rows])) for k in rows[0]}


def loss(m, obs_by_class):
    q = ["p25", "p50", "p75", "p90"]
    mod = np.log([m[f"internal_wait_{c}_{k}"] for c in ("conti", "final") for k in q])
    o = np.log([obs_by_class[c][k] for c in ("conti", "final") for k in q])
    return float(np.sum((mod - o) ** 2))


def welch(inp, params, reps=10, weeks=20):
    """Weekly mean stage-decision time by arrival week (no warm-up), averaged over replications."""
    out = []
    for s in np.random.SeedSequence(C.SEED_CALIB + 1).spawn(reps):
        ups, _, _ = sim.simulate(inp, C.POLICIES["B0"], params, int(s.generate_state(1)[0]), 0, weeks, 4)
        wk = np.array([int(u.t // sim.MIN_WEEK) for u in ups])
        dec = np.array([(u.decided_t - u.t) / 60 for u in ups])
        out.append([float(np.mean(dec[wk == w])) if np.any(wk == w) else np.nan for w in range(weeks)])
    return np.nanmean(np.array(out), axis=0).tolist()


def main():
    inp = json.loads((C.RESULTS / "inputs.json").read_text())
    obs = inp["targets"]["internal_wait_h"]
    obs_c = inp["targets"]["internal_wait_by_class_h"]
    off_obs = inp["informal"]["share_internal_decisions_official"]
    table = []
    for combo in itertools.product(*GRID.values()):
        kw = dict(zip(GRID, combo), handling_mean_min=C.REVIEW_MIN)
        m = mean_of(run(inp, sim.Params(**kw), C.CALIB_REPS, C.SEED_CALIB))
        table.append(dict(**kw, loss=loss(m, obs_c), **m))
    table.sort(key=lambda r: r["loss"])
    best = {k: table[0][k] for k in GRID}
    best["handling_mean_min"] = C.REVIEW_MIN
    p = sim.Params(**best)
    m = mean_of(run(inp, p, 30, C.SEED_CALIB + 2))   # fresh replications for validation
    conti = inp["targets"]["conti_stage_decision"]
    infm = inp["informal"]
    validation = [(f"Manjeso decision time, {c} p{k[1:]} (h)", obs_c[c][k], m[f"internal_wait_{c}_{k}"], "fitted")
                  for c in ("conti", "final") for k in ("p25", "p50", "p75", "p90")]
    validation += [
        ("Manjeso decision time, all p50 (h)", obs["p50"], m["internal_wait_p50"], "validation"),
        ("Manjeso decision time, all p90 (h)", obs["p90"], m["internal_wait_p90"], "validation"),
        ("Manjeso decisions in official hours", off_obs, m["internal_share_official"], "validation"),
        ("Manjeso decisions on weekday evenings", infm["share_internal_decisions_evening"], m["internal_share_evening"], "validation"),
        ("Manjeso decisions at weekends", infm["share_internal_decisions_weekend"], m["internal_share_weekend"], "validation"),
        ("Conti decided within 24 h", conti["within_24h"], m["conti_within_24h"], "validation"),
        ("Conti decided within 48 h", conti["within_48h"], m["within_sla_conti"], "validation"),
        ("Conti decision time median (h)", conti["median_h"], m["conti_median_h"], "validation"),
        ("Conti decision time p90 (h)", conti["p90_h"], m["conti_p90_h"], "validation"),
        ("Conti decided first by Manjeso", conti["internal_first"], m["conti_internal_first"], "validation"),
    ]
    out = dict(grid=GRID, best=best, best_loss=table[0]["loss"], top=table[:10],
               validation=[dict(measure=a, observed=b, simulated=c, role=d) for a, b, c, d in validation],
               baseline_mean=m, welch_weekly_mean_h=welch(inp, p))
    (C.RESULTS / "calibration.json").write_text(json.dumps(out, indent=1))
    print("best", best, "loss %.3f" % table[0]["loss"])
    for r in table[:5]:
        print("  ", {k: r[k] for k in GRID}, "loss %.3f" % r["loss"])
    for a, b, c, d in validation:
        print(f"  {a:40s} obs {b:7.3f}  sim {c:7.3f}  ({d})")
    print("  welch", np.round(out["welch_weekly_mean_h"], 1).tolist())
    print("  utilisation %.3f, informal share of items %.3f, Monday backlog %.1f" % (
        m["utilisation"], m["informal_item_share"], m["monday_backlog"]))


if __name__ == "__main__":
    main()
