"""Input analysis for the review-desk simulation (current single-approval regime).

Reads data/processed/ (built by src/preprocess.py) and writes results/inputs.json with
  * arrivals: batch-start rate by weekday and hour, weekly volume multipliers, batch templates;
  * advertiser: response probability by class and empirical delays by arrival time bucket;
  * internal handling time per item (gaps between consecutive decisions in one sitting), fitted;
  * informal off-hours checks: probability per weekday evening / weekend day and start times;
  * calibration and validation targets from the observed data.
Run: python src/inputs.py
"""
import json

import numpy as np
import pandas as pd
from scipy import stats

import config as C

HOL = {pd.Timestamp(d).date() for d in C.HOLIDAYS}


def read(name):
    df = pd.read_csv(C.PROC / name, encoding="utf-8-sig", low_memory=False)
    for c in [c for c in df.columns if c.endswith("_at")]:
        df[c] = pd.to_datetime(df[c], utc=True).dt.tz_convert(C.TZ)
    return df


def touches_holiday(start, end):
    if pd.isna(start) or pd.isna(end):
        return False
    d0, d1 = start.date(), end.date()
    return any(d0 <= h <= d1 for h in HOL)


def bucket(ts):
    """Arrival-time bucket used for the advertiser delay: weekday office hours, weekday off-hours, weekend."""
    wd, h = ts.dt.dayofweek, ts.dt.hour
    return np.where(wd >= 5, "weekend",
                    np.where((h >= C.OFFICIAL_START) & (h < C.OFFICIAL_END), "weekday_office", "weekday_off"))


def describe(x):
    x = pd.Series(x, dtype=float).dropna()
    q = x.quantile([.25, .5, .75, .9]).to_list()
    return dict(n=int(len(x)), mean=float(x.mean()), p25=q[0], p50=q[1], p75=q[2], p90=q[3])


# ----------------------------------------------------------------------------- arrivals
def arrival_inputs(sub):
    a = sub[(sub["requires_review"] == 1) & (sub["submitted_at"] >= C.REGIME_START)
            & (sub["submitted_at"] <= C.SNAPSHOT)].sort_values("submitted_at").copy()
    a["key"] = a["campaign_id"].fillna(a["order_id"]) + "|" + a["stage"]
    gap = a.groupby("key")["submitted_at"].diff().dt.total_seconds() / 60
    a["new_batch"] = gap.isna() | (gap > C.BATCH_WINDOW_MIN)
    a["batch_no"] = a.groupby("key")["new_batch"].cumsum()
    a["batch_id"] = a["key"] + "#" + a["batch_no"].astype(str)
    b = a.groupby("batch_id").agg(start=("submitted_at", "min"), size=("submission_ref", "size"),
                                  stage=("stage", "first"))
    a = a.join(b["start"], on="batch_id")
    a["offset_min"] = (a["submitted_at"] - a["start"]).dt.total_seconds() / 60
    offsets = a.groupby("batch_id")["offset_min"].apply(lambda s: sorted(round(v, 2) for v in s))
    b["offsets"] = offsets
    b["final"] = (b["stage"] == "final").astype(int)

    lo, hi = C.FULL_WEEKS
    bw = b[(b["start"] >= lo) & (b["start"] < hi)].copy()
    n_weeks = (hi - lo).days / 7
    bw["week"] = ((bw["start"] - lo).dt.days // 7).astype(int)
    weekly = bw.groupby("week").size().reindex(range(int(n_weeks)), fill_value=0)
    p_day = bw["start"].dt.dayofweek.value_counts(normalize=True).reindex(range(7), fill_value=0)
    wkend = bw["start"].dt.dayofweek >= 5
    p_hour_wd = bw.loc[~wkend, "start"].dt.hour.value_counts(normalize=True).reindex(range(24), fill_value=0)
    p_hour_we = bw.loc[wkend, "start"].dt.hour.value_counts(normalize=True).reindex(range(24), fill_value=0)
    uploads_full = a[(a["submitted_at"] >= lo) & (a["submitted_at"] < hi)]

    # Dispersion check: are weekly batch counts Poisson? (index of dispersion)
    disp = float(weekly.var(ddof=1) / weekly.mean())
    chi2_p = float(stats.chi2.sf(disp * (len(weekly) - 1), len(weekly) - 1))
    return dict(
        batches_per_week=float(weekly.mean()),
        weekly_batches=weekly.astype(int).to_list(),
        weekly_uploads=uploads_full.groupby(((uploads_full["submitted_at"] - lo).dt.days // 7)).size().to_list(),
        uploads_per_week=float(len(uploads_full) / n_weeks),
        p_day=p_day.round(6).to_list(), p_hour_weekday=p_hour_wd.round(6).to_list(),
        p_hour_weekend=p_hour_we.round(6).to_list(),
        templates=[dict(final=int(r.final), offsets=list(r.offsets)) for r in b.itertuples()],
        n_batches=int(len(b)), n_uploads=int(len(a)),
        mean_batch_size=float(b["size"].mean()), share_in_multi_batches=float((b["size"] > 1).mul(b["size"]).sum() / b["size"].sum()),
        share_final=float(a["stage"].eq("final").mean()),
        weekly_dispersion_index=disp, weekly_poisson_p=chi2_p,
        arrivals_off_official=float(((a["submitted_at"].dt.dayofweek >= 5) | (a["submitted_at"].dt.hour < C.OFFICIAL_START)
                                     | (a["submitted_at"].dt.hour >= C.OFFICIAL_END)).mean()),
    ), a


# ----------------------------------------------------------------------------- advertiser
def advertiser_inputs(sub, svc):
    a = sub[(sub["requires_review"] == 1) & (sub["submitted_at"] >= C.REGIME_START) & (sub["n_decisions"] > 0)].copy()
    a["cls"] = np.where(a["stage"] == "final", "final", "conti")
    p_resp = a.groupby("cls")["first_advertiser_decision_at"].apply(lambda s: float(s.notna().mean())).to_dict()

    d = svc[(svc["use_for_service_time_normal"] == 1) & (svc["reviewer_type"] == "advertiser")
            & (svc["review_requested_at"] >= C.REGIME_START)].sort_values("review_completed_at")
    d = d.drop_duplicates("submission_ref")  # first advertiser decision per upload
    d = d.assign(bucket=bucket(d["review_requested_at"]))
    delays = {k: g["review_elapsed_minutes"].round(2).to_list() for k, g in d.groupby("bucket")}
    summary = {k: describe(np.array(v) / 60) for k, v in delays.items()}

    # If the advertiser decides a conti upload first, how often does Manjeso still record a decision?
    c = a[a["cls"] == "conti"]
    adv_first = c["first_advertiser_decision_at"].notna() & (
        c["first_internal_decision_at"].isna() | (c["first_advertiser_decision_at"] < c["first_internal_decision_at"]))
    still = float(c.loc[adv_first, "first_internal_decision_at"].notna().mean())
    # KS test: do delays differ by bucket? (pairwise two-sample KS on hours)
    ks = {}
    keys = sorted(delays)
    for i in range(len(keys)):
        for j in range(i + 1, len(keys)):
            s = stats.ks_2samp(delays[keys[i]], delays[keys[j]])
            ks[f"{keys[i]}~{keys[j]}"] = dict(stat=float(s.statistic), p=float(s.pvalue))
    return dict(p_respond=p_resp, delays_min=delays, delay_summary_h=summary,
                p_internal_after_adv_first=still, n_conti_adv_first=int(adv_first.sum()), ks_by_bucket=ks)


# ----------------------------------------------------------------------------- internal
def handling_inputs(rs):
    d = rs[(rs["reviewer_type"] == "internal") & (rs["has_decision"] == 1) & (rs["requires_review"] == 1)
           & (rs["review_completed_at"] >= C.REGIME_START) & (rs["is_bulk_confirm_all"] == 0)]
    t = d["review_completed_at"].sort_values()
    gap = t.diff().dt.total_seconds().div(60).dropna()
    x = gap[(gap > 0.05) & (gap <= 15)].to_numpy()
    fits = {}
    for name, dist in [("gamma", stats.gamma), ("lognormal", stats.lognorm), ("weibull", stats.weibull_min),
                       ("exponential", stats.expon)]:
        p = dist.fit(x, floc=0)
        ll = float(np.sum(dist.logpdf(x, *p)))
        k = len(p) - 1
        ks = stats.kstest(x, dist.cdf, args=p)
        fits[name] = dict(params=[float(v) for v in p], aic=2 * k - 2 * ll, ks_stat=float(ks.statistic),
                          mean=float(dist.mean(*p)))
    best = min(fits, key=lambda k: fits[k]["aic"])
    return dict(sample=describe(x), fits=fits, best=best, n_decisions=int(len(d)),
                share_gaps_under_2min=float((gap < 2).mean()), share_gaps_under_10min=float((gap < 10).mean()))


def informal_inputs(rs):
    d = rs[(rs["reviewer_type"] == "internal") & (rs["has_decision"] == 1) & (rs["requires_review"] == 1)
           & (rs["review_completed_at"] >= C.REGIME_START) & (rs["is_bulk_confirm_all"] == 0)]
    t = d["review_completed_at"]
    days = pd.date_range(C.REGIME_START.normalize(), C.SNAPSHOT.normalize() - pd.Timedelta(days=1), freq="D")
    workdays = [x for x in days if x.dayofweek < 5 and x.date() not in HOL]
    offdays = [x for x in days if x.dayofweek >= 5]
    eve = t[(t.dt.dayofweek < 5) & (t.dt.hour >= C.OFFICIAL_END)]
    eve_first = eve.groupby(eve.dt.normalize()).min()
    eve_first = eve_first[[x.date() not in HOL for x in eve_first.index]]
    we = t[t.dt.dayofweek >= 5]
    we_first = we.groupby(we.dt.normalize()).min()
    mins = lambda s: ((s - s.dt.normalize()).dt.total_seconds() / 60).round(1).to_list()
    official = (t.dt.dayofweek < 5) & (t.dt.hour >= C.OFFICIAL_START) & (t.dt.hour < C.OFFICIAL_END)
    # Items handled per informal check: decisions on that evening / weekend day.
    eve_counts = eve.groupby(eve.dt.normalize()).size()
    eve_counts = eve_counts[[x.date() not in HOL for x in eve_counts.index]].to_list()
    we_counts = we.groupby(we.dt.normalize()).size().to_list()
    eve_first, we_first = eve_first.reset_index(drop=True), we_first.reset_index(drop=True)  # keep KST
    assert (eve_first.dt.hour >= C.OFFICIAL_END).all()
    return dict(p_evening=float(len(eve_first) / len(workdays)), evening_start_min=mins(eve_first),
                p_weekend=float(len(we_first) / len(offdays)), weekend_start_min=mins(we_first),
                evening_items=[int(v) for v in eve_counts], weekend_items=[int(v) for v in we_counts],
                n_workdays=len(workdays), n_weekend_days=len(offdays),
                share_internal_decisions_official=float(official.mean()),
                share_internal_decisions_evening=float(((t.dt.dayofweek < 5) & (t.dt.hour >= C.OFFICIAL_END)).mean()),
                share_internal_decisions_weekend=float((t.dt.dayofweek >= 5).mean()))


# ----------------------------------------------------------------------------- targets
def targets(sub, svc):
    s = svc[(svc["use_for_service_time_normal"] == 1) & (svc["reviewer_type"] == "internal")
            & (svc["review_requested_at"] >= C.REGIME_START)]
    keep = [not touches_holiday(a, b) for a, b in zip(s["review_requested_at"], s["review_completed_at"])]
    s = s[keep]
    internal_wait = describe(s["review_elapsed_hours"])
    by_class = {k: describe(g["review_elapsed_hours"]) for k, g in s.groupby(np.where(s["stage"] == "final", "final", "conti"))}

    a = sub[(sub["requires_review"] == 1) & (sub["submitted_at"] >= C.REGIME_START) & (sub["n_decisions"] > 0)
            & (sub["stage"] != "final") & (sub["first_decision_is_bulk"] == 0)].copy()
    a = a[[not touches_holiday(x, y) for x, y in zip(a["submitted_at"], a["first_decision_at"])]]
    a = a[a["submitted_at"] < C.SNAPSHOT - pd.Timedelta(hours=C.SLA_HOURS)]
    conti = dict(n=int(len(a)), within_48h=float((a["first_decision_hours"] <= C.SLA_HOURS).mean()),
                 within_24h=float((a["first_decision_hours"] <= 24).mean()),
                 median_h=float(a["first_decision_hours"].median()),
                 p90_h=float(a["first_decision_hours"].quantile(.9)),
                 internal_first=float((a["first_decision_by"] == "internal").mean()))
    return dict(internal_wait_h=internal_wait, internal_wait_by_class_h=by_class, conti_stage_decision=conti)


def main():
    sub = read("submissions.csv")
    rs = read("review_sessions_clean.csv")
    svc = read("service_times.csv")
    arr, _ = arrival_inputs(sub)
    out = dict(window=[str(C.REGIME_START), str(C.SNAPSHOT)], full_weeks=[str(x) for x in C.FULL_WEEKS],
               arrivals=arr, advertiser=advertiser_inputs(sub, svc), handling=handling_inputs(rs),
               informal=informal_inputs(rs), targets=targets(sub, svc))
    C.RESULTS.mkdir(exist_ok=True)
    (C.RESULTS / "inputs.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))

    a, adv, h, inf, tg = out["arrivals"], out["advertiser"], out["handling"], out["informal"], out["targets"]
    print(f"arrivals: {a['uploads_per_week']:.1f} uploads/wk, {a['batches_per_week']:.1f} batches/wk, "
          f"mean batch {a['mean_batch_size']:.2f}, in multi-upload batches {a['share_in_multi_batches']:.2f}, "
          f"final {a['share_final']:.2f}, off-official {a['arrivals_off_official']:.2f}")
    print(f"  weekly uploads {a['weekly_uploads']}  weekly batches {a['weekly_batches']}  "
          f"dispersion {a['weekly_dispersion_index']:.1f} (Poisson p={a['weekly_poisson_p']:.2g})")
    print(f"  p_day {np.round(a['p_day'], 3).tolist()}")
    print(f"advertiser: p_respond {adv['p_respond']}, internal still decides after adv-first "
          f"{adv['p_internal_after_adv_first']:.2f} (n={adv['n_conti_adv_first']})")
    for k, v in adv["delay_summary_h"].items():
        print(f"  delay {k:15s} n={v['n']:4d} median {v['p50']:.1f} h p90 {v['p90']:.1f} h")
    print(f"  KS by bucket {json.dumps({k: round(v['p'], 4) for k, v in adv['ks_by_bucket'].items()})}")
    print(f"handling: n={h['sample']['n']} mean {h['sample']['mean']:.2f} min median {h['sample']['p50']:.2f}; best fit {h['best']} "
          + ", ".join(f"{k}: AIC {v['aic']:.0f} KS {v['ks_stat']:.3f}" for k, v in h["fits"].items()))
    print(f"informal: p_evening {inf['p_evening']:.2f} (of {inf['n_workdays']} workdays), p_weekend {inf['p_weekend']:.2f} "
          f"(of {inf['n_weekend_days']}); internal decisions official {inf['share_internal_decisions_official']:.2f}, "
          f"evening {inf['share_internal_decisions_evening']:.2f}, weekend {inf['share_internal_decisions_weekend']:.2f}")
    print(f"targets: internal wait h {json.dumps({k: round(v, 2) for k, v in tg['internal_wait_h'].items()})}")
    print(f"         conti stage decision {json.dumps({k: round(v, 3) for k, v in tg['conti_stage_decision'].items()})}")


if __name__ == "__main__":
    main()
