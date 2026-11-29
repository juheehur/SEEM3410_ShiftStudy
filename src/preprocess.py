"""Preprocess the Manjeso review-desk extract (2026-07-01 ~ 2026-11-29 KST).

Inputs (data/raw/): ad_orders.csv, event_logs.csv, review_sessions.csv
Outputs (data/processed/):
  ad_orders_clean.csv        typed orders + flag columns + scope + lead times
  review_sessions_clean.csv  typed review rows + joins + use_for_* columns
  event_logs_clean.csv       typed events + flag columns + event_category
  submissions.csv            one row per submission (arrival, decisions, queue exit)
  interarrival_times.csv     submission arrivals in the period, inter-arrival gaps
  service_times.csv          every review decision with its service-time eligibility
  revision_times.csv         every revision request with the creator's turnaround
  daily_arrivals.csv         daily counts (orders, submissions, decisions, queue)
  queue_length_hourly.csv    review-queue length at the top of every hour
  baseline_performance.csv   current-state KPIs with formula, sample and exclusions
  validation_vs_descriptive.csv  recomputed numbers vs descriptive_statistics.csv

Rules: no source row is deleted or changed. Exclusions are 0/1 columns
(use_for_*), following data_quality_report.md. Run:  python3 src/preprocess.py
"""
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parents[1] / "data" / "raw"
OUT = HERE.parent / "processed"
ENC = "utf-8-sig"  # same as the source files; opens correctly in Excel
KST = "Asia/Seoul"
PERIOD_START = pd.Timestamp("2026-07-01 00:00:00", tz=KST)
SNAPSHOT = pd.Timestamp("2026-11-29 15:54:36", tz=KST)
REVIEW_MODES = ["matched", "bid", "agency"]
NO_REVIEW_MODES = ["contest", "reuse"]
SLA_HOURS = 48
BATCH_WINDOW_MIN = 60
SMALL_SAMPLE = 30
NORMAL_MAX_MIN = 14 * 24 * 60  # same 14-day cut as the extract's over_14days flag

# Columns the extract documents as "DB 미기록 / 추출 불가" (always empty).
ALWAYS_EMPTY = {
    "ad_orders": ["accepted_at", "original_deadline_at"],
    "review_sessions": ["review_started_at", "active_review_minutes"],
}
ORDER_BOOL_COLS = [
    "is_portfolio_task", "script_due_has_time", "storyboard_due_has_time",
    "started_before_period", "is_on_time_final", "final_approval_by_bulk",
    "is_on_time_final_by_first_final_submission",
]
EVENT_CATEGORY = {
    "ORDER_CREATED": "order", "CREATOR_ASSIGNED": "order", "CANCELLED": "order",
    "ADVERTISER_CREATOR_CONFIRMED": "order", "DELIVERED": "order",
    "CREATOR_APPLIED": "application",
    "DRAFT_SUBMITTED": "submission", "ARTWORK_SUBMITTED": "submission",
    "FINAL_SUBMITTED": "submission", "REVISION_SUBMITTED": "submission",
    "INTERNAL_APPROVED": "review_decision", "ADVERTISER_APPROVED": "review_decision",
    "INTERNAL_REVISION_REQUESTED": "review_decision",
    "ADVERTISER_REVISION_REQUESTED": "review_decision", "FINAL_APPROVED": "review_decision",
    "SYSTEM_STATUS_APPROVED": "system", "STEP_PASSED_WITHOUT_REVIEW": "system",
    "PUBLISHED": "publish", "UPLOAD_ASSIGNED": "publish",
    "UPLOAD_ACKNOWLEDGED": "publish", "UPLOAD_CHANGE_REQUESTED": "publish",
    "CAMPAIGN_STATUS_CHANGED": "campaign",
    "REUSE_REVISION_DONE": "reuse", "REUSE_REVISION_UNDONE": "reuse",
}


# --------------------------------------------------------------------------- helpers
def read_raw(name: str) -> pd.DataFrame:
    df = pd.read_csv(HERE / name, encoding=ENC, dtype=str, keep_default_na=False)
    df = df.apply(lambda s: s.str.strip())
    return df.where(df != "", np.nan)


def parse_datetimes(df: pd.DataFrame) -> pd.DataFrame:
    for c in [c for c in df.columns if c.endswith("_at")]:
        df[c] = pd.to_datetime(df[c], format="ISO8601", utc=True).dt.tz_convert(KST)
    return df


def to01(s: pd.Series) -> pd.Series:
    bad = set(s.dropna().unique()) - {"True", "False"}
    assert not bad, f"unexpected boolean values {bad}"
    return s.map({"True": 1, "False": 0}).astype("Int8")


def add_flag_columns(df: pd.DataFrame) -> pd.DataFrame:
    dummies = df["quality_flags"].fillna("").str.get_dummies(sep="|")
    dummies = dummies.drop(columns=[""], errors="ignore").astype("int8")
    dummies.columns = ["flag_" + c for c in dummies.columns]
    return pd.concat([df, dummies], axis=1)


def flag(df: pd.DataFrame, name: str) -> pd.Series:
    col = "flag_" + name
    return df[col].astype(bool) if col in df else pd.Series(False, index=df.index)


def drop_always_empty(df: pd.DataFrame, table: str) -> pd.DataFrame:
    cols = ALWAYS_EMPTY.get(table, [])
    for c in cols:
        assert df[c].isna().all(), f"{table}.{c} is documented as empty but has values"
    return df.drop(columns=cols)


def hours_between(a: pd.Series, b: pd.Series) -> pd.Series:
    return ((b - a).dt.total_seconds() / 3600).round(4)


def minutes_between(a: pd.Series, b: pd.Series) -> pd.Series:
    return ((b - a).dt.total_seconds() / 60).round(3)


def write(df: pd.DataFrame, name: str) -> None:
    out = df.copy()
    for c in out.columns:
        if isinstance(out[c].dtype, pd.DatetimeTZDtype):
            out[c] = out[c].dt.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    out.to_csv(OUT / name, index=False, encoding=ENC)
    print(f"  {name:32s} {len(out):6d} rows x {out.shape[1]} cols")


# --------------------------------------------------------------------------- clean tables
def clean_orders(raw: pd.DataFrame) -> pd.DataFrame:
    ao = parse_datetimes(drop_always_empty(raw.copy(), "ad_orders"))
    for c in ["page_count", "n_published", "revision_count", "n_submissions"]:
        ao[c] = pd.to_numeric(ao[c]).astype("Int64")
    ao["delay_hours_final"] = pd.to_numeric(ao["delay_hours_final"]).round(4)
    for c in ORDER_BOOL_COLS:
        ao[c] = to01(ao[c])
    ao = add_flag_columns(ao)

    ao["is_deleted"] = (ao["status"] == "Deleted(unassigned)").astype("int8")
    ao["requires_review"] = ao["ad_type"].isin(REVIEW_MODES).astype("int8")
    ao["analysis_scope"] = np.select(
        [ao["is_deleted"] == 1, ao["ad_type"].isin(REVIEW_MODES), ao["ad_type"].isin(NO_REVIEW_MODES)],
        ["deleted", "core_review_mode", "no_review_mode"], default="unknown")
    ao["in_core_scope"] = (ao["analysis_scope"] == "core_review_mode").astype("int8")
    ao["is_open_at_snapshot"] = flag(ao, "open_at_snapshot").astype("int8")

    ao["lead_h_created_to_final_approved"] = hours_between(ao["created_at"], ao["approved_at"])
    ao["lead_h_first_submit_to_final_approved"] = hours_between(ao["first_submitted_at"], ao["approved_at"])
    ao["lead_h_created_to_delivered"] = hours_between(ao["created_at"], ao["delivered_at"])
    ao["lead_h_created_to_published"] = hours_between(ao["created_at"], ao["published_at"])
    ao["lead_h_final_approved_to_published"] = hours_between(ao["approved_at"], ao["published_at"])
    # Final approvals recorded by the bulk "confirm all" button carry a late completion time.
    ao["completion_time_reliable"] = (ao["final_approval_by_bulk"] == 0).astype("int8")
    return ao


def clean_reviews(raw: pd.DataFrame, orders: pd.DataFrame) -> pd.DataFrame:
    rs = parse_datetimes(drop_always_empty(raw.copy(), "review_sessions"))
    rs["revision_round"] = pd.to_numeric(rs["revision_round"]).astype("Int64")
    rs["episode_no"] = pd.to_numeric(rs["episode_no"]).astype("Int64")
    for c in ["review_elapsed_minutes", "revision_turnaround_minutes"]:
        rs[c] = pd.to_numeric(rs[c])
    rs = add_flag_columns(rs)

    o = orders.set_index("order_id")
    for c in ["campaign_id", "advertiser_id", "creator_id", "delivery_type", "content_type", "page_count"]:
        rs[c] = rs["order_id"].map(o[c])

    rs["has_decision"] = rs["review_completed_at"].notna().astype("int8")
    rs["submission_kind"] = np.where(rs["revision_round"] == 0, "new", "resubmission")
    rs["review_kind"] = np.where(rs["revision_round"] == 0, "first_review", "re_review")
    rs["requires_review"] = rs["campaign_mode"].isin(REVIEW_MODES).astype("int8")
    rs["is_bulk_confirm_all"] = flag(rs, "bulk_confirm_all").astype("int8")
    rs["decided_after_closed_or_superseded"] = (
        flag(rs, "decided_after_superseded") | flag(rs, "decided_after_status_approved")).astype("int8")
    before = flag(rs, "requested_before_period")
    base = (rs["has_decision"] == 1) & (rs["requires_review"] == 1) & ~before \
        & (rs["decided_after_closed_or_superseded"] == 0)
    rs["use_for_service_time"] = (base & (rs["is_bulk_confirm_all"] == 0)).astype("int8")
    # Bulk confirms are real outcomes with unreliable timing, so they stay in the probability sample.
    rs["use_for_revision_prob"] = base.astype("int8")
    # "Normal" timing sample: also drop decisions whose recorded time looks like a missed or
    # accidental click (< 1 min or > 14 days after the request). Outcomes are kept for probabilities:
    # dropping them would remove late-recorded approvals only and inflate the revision rate.
    timing_reasons = {"bulk_confirm_all": "bulk_confirm", "under_1min": "under_1min",
                      "over_14days": "over_14days", "decided_after_superseded": "decided_after_superseded",
                      "decided_after_status_approved": "decided_after_status_approved"}
    reason = pd.Series("", index=rs.index)
    for fl, label in timing_reasons.items():
        reason = reason.where(~flag(rs, fl), reason + "|" + label)
    rs["timing_error_reason"] = reason.str.strip("|").replace("", np.nan)
    rs["suspected_timing_error"] = rs["timing_error_reason"].notna().astype("int8")
    rs["use_for_service_time_normal"] = (
        (rs["use_for_service_time"] == 1) & ~flag(rs, "under_1min") & ~flag(rs, "over_14days")).astype("int8")

    rs["review_elapsed_hours"] = (rs["review_elapsed_minutes"] / 60).round(4)
    rs["decided_within_48h"] = np.where(
        rs["has_decision"] == 1, (rs["review_elapsed_hours"] <= SLA_HOURS).astype(float), np.nan)
    rs["decided_within_48h"] = rs["decided_within_48h"].astype("Int8")
    rs["decision_seq_in_submission"] = (
        rs[rs["has_decision"] == 1].groupby("submission_ref")["review_completed_at"]
        .rank(method="first").astype("Int64"))
    rs["request_weekday"] = rs["review_requested_at"].dt.dayofweek  # 0 = Monday
    rs["request_hour"] = rs["review_requested_at"].dt.hour
    return rs


def clean_events(raw: pd.DataFrame) -> pd.DataFrame:
    ev = parse_datetimes(raw.copy())
    for c in ["revision_round", "episode_no", "in_extraction_period"]:
        ev[c] = pd.to_numeric(ev[c]).astype("Int64")
    ev = add_flag_columns(ev)
    unknown = set(ev["event_type"]) - set(EVENT_CATEGORY)
    assert not unknown, f"unmapped event types {unknown}"
    ev["event_category"] = ev["event_type"].map(EVENT_CATEGORY)
    ev["event_date"] = ev["event_at"].dt.strftime("%Y-%m-%d")
    ev["event_weekday"] = ev["event_at"].dt.dayofweek
    ev["event_hour"] = ev["event_at"].dt.hour
    return ev


# --------------------------------------------------------------------------- submissions
def build_submissions(rs: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    keep = ["submission_ref", "order_id", "campaign_id", "advertiser_id", "campaign_mode",
            "requires_review", "stage", "episode_no", "revision_round", "submission_kind",
            "submitted_at", "page_count", "content_type"]
    sub = rs.drop_duplicates("submission_ref")[keep].copy()
    sub = sub.sort_values(["submitted_at", "submission_ref"]).reset_index(drop=True)
    sub["in_period"] = sub["submitted_at"].between(PERIOD_START, SNAPSHOT).astype("int8")

    # Supersession: the next version of the same order, stage and agency episode.
    key = [sub["order_id"], sub["stage"], sub["episode_no"].fillna(-1)]
    sub["next_submission_at"] = sub.groupby(key)["submitted_at"].shift(-1)

    dec = rs[rs["has_decision"] == 1].sort_values("review_completed_at")
    g = dec.groupby("submission_ref")
    first = g.first()
    sub = sub.set_index("submission_ref")
    sub["n_decisions"] = g.size().reindex(sub.index).fillna(0).astype(int)
    sub["first_decision_at"] = first["review_completed_at"]
    sub["first_decision_by"] = first["reviewer_type"]
    sub["first_decision_result"] = first["review_result"]
    sub["first_decision_is_bulk"] = first["is_bulk_confirm_all"].astype("Int8")
    for side in ["internal", "advertiser"]:
        s = dec[dec["reviewer_type"] == side].groupby("submission_ref")
        sub[f"first_{side}_decision_at"] = s["review_completed_at"].min()
        sub[f"{side}_result"] = s["review_result"].first()
    sub["first_revision_request_at"] = (
        dec[dec["review_result"] == "revision_requested"].groupby("submission_ref")["review_completed_at"].min())
    sub["any_revision_requested"] = sub["first_revision_request_at"].notna().astype("int8")

    undecided = rs[rs["has_decision"] == 0].drop_duplicates("submission_ref").set_index("submission_ref")
    sub["outcome"] = np.where(sub["any_revision_requested"] == 1, "revision_requested",
                              np.where(sub["n_decisions"] > 0, "approved", None))
    sub["outcome"] = sub["outcome"].fillna(undecided["review_result"])

    approved_ev = ev[ev["submission_ref"].notna() & (ev["new_status"] == "Approved")]
    sub["status_approved_at"] = approved_ev.groupby("submission_ref")["event_at"].min()

    # Queue exits. "Any": the first decision by anyone, or a newer version, whichever is first.
    sub["queue_exit_any_at"] = sub[["first_decision_at", "next_submission_at"]].min(axis=1)
    # "Internal": internal decision, or the submission closes without one (status Approved,
    # a revision request from either side, or a newer version).
    sub["queue_exit_internal_at"] = sub[["first_internal_decision_at", "status_approved_at",
                                         "first_revision_request_at", "next_submission_at"]].min(axis=1)
    sub["first_decision_hours"] = hours_between(sub["submitted_at"], sub["first_decision_at"])
    sub["first_decision_within_48h"] = np.where(
        sub["first_decision_at"].notna(), (sub["first_decision_hours"] <= SLA_HOURS).astype(float), np.nan)
    sub["first_decision_within_48h"] = sub["first_decision_within_48h"].astype("Int8")
    sub["submitted_weekday"] = sub["submitted_at"].dt.dayofweek
    sub["submitted_hour"] = sub["submitted_at"].dt.hour
    return sub.reset_index()


# --------------------------------------------------------------------------- processed tables
def build_interarrival(sub: pd.DataFrame) -> pd.DataFrame:
    a = sub[sub["in_period"] == 1].copy().sort_values(["submitted_at", "submission_ref"])
    a = a.rename(columns={"submitted_at": "arrival_at"})
    gap = lambda s: s.diff().dt.total_seconds() / 60
    a["interarrival_minutes_all"] = gap(a["arrival_at"])
    a["interarrival_minutes_same_stage"] = a.groupby("stage")["arrival_at"].transform(gap)
    a["interarrival_minutes_same_kind"] = a.groupby("submission_kind")["arrival_at"].transform(gap)
    a["same_campaign_as_previous"] = (a["campaign_id"] == a["campaign_id"].shift()).astype("int8")
    within = a.groupby(["campaign_id", "stage"], dropna=False)["arrival_at"].transform(gap)
    a["batch_within_60min_same_campaign_stage"] = (within <= BATCH_WINDOW_MIN).astype("int8")
    rv = a["requires_review"] == 1
    a.loc[rv, "interarrival_minutes_review_modes"] = gap(a.loc[rv, "arrival_at"])
    for c in [c for c in a.columns if c.startswith("interarrival_")]:
        a[c] = a[c].round(3)
    cols = ["submission_ref", "order_id", "campaign_id", "stage", "submission_kind", "campaign_mode",
            "requires_review", "arrival_at", "submitted_weekday", "submitted_hour",
            "interarrival_minutes_all", "interarrival_minutes_same_stage", "interarrival_minutes_same_kind",
            "interarrival_minutes_review_modes", "same_campaign_as_previous",
            "batch_within_60min_same_campaign_stage"]
    return a[cols]


def build_service_times(rs: pd.DataFrame) -> pd.DataFrame:
    s = rs[rs["has_decision"] == 1].copy()
    s["active_review_minutes"] = np.nan  # not recorded in the DB; kept so the column is explicit
    s["time_basis"] = "elapsed_request_to_decision"
    cols = ["review_id", "order_id", "submission_ref", "reviewer_id", "reviewer_type", "stage",
            "episode_no", "revision_round", "review_kind", "campaign_mode", "content_type", "page_count",
            "review_requested_at", "review_completed_at", "review_result", "review_elapsed_minutes",
            "review_elapsed_hours", "decided_within_48h", "decision_seq_in_submission",
            "active_review_minutes", "time_basis", "is_bulk_confirm_all",
            "decided_after_closed_or_superseded", "suspected_timing_error", "timing_error_reason",
            "use_for_service_time", "use_for_service_time_normal", "use_for_revision_prob",
            "quality_flags"]
    return s[cols]


def build_revision_times(rs: pd.DataFrame) -> pd.DataFrame:
    r = rs[rs["review_result"] == "revision_requested"].copy()
    r["resubmitted"] = r["revision_submitted_at"].notna().astype("int8")
    r["revision_turnaround_hours"] = (r["revision_turnaround_minutes"] / 60).round(4)
    t = r["revision_turnaround_minutes"]
    r["use_for_turnaround_normal"] = t.between(1, NORMAL_MAX_MIN).astype("int8")
    cols = ["review_id", "order_id", "submission_ref", "reviewer_id", "reviewer_type", "stage",
            "episode_no", "revision_round", "campaign_mode", "revision_requested_at",
            "revision_submitted_at", "revision_turnaround_minutes", "revision_turnaround_hours",
            "resubmitted", "use_for_revision_prob", "use_for_turnaround_normal", "quality_flags"]
    return r[cols]


def build_exclusion_summary(rs: pd.DataFrame, rev: pd.DataFrame) -> pd.DataFrame:
    """Step-by-step row counts from all rows down to the normal samples."""
    rows = []

    def waterfall(table, steps, start):
        mask = pd.Series(True, index=start.index)
        prev = len(start)
        rows.append(dict(table=table, step=0, rule="all rows", removed=0, remaining=prev))
        for i, (rule, keep) in enumerate(steps, 1):
            mask &= keep
            rows.append(dict(table=table, step=i, rule=rule, removed=prev - int(mask.sum()),
                             remaining=int(mask.sum())))
            prev = int(mask.sum())

    waterfall("service_times (review time)", [
        ("decision recorded", rs["has_decision"] == 1),
        ("review mode (not contest/reuse)", rs["requires_review"] == 1),
        ("requested in period", ~flag(rs, "requested_before_period")),
        ("not decided on an old version / after approval", rs["decided_after_closed_or_superseded"] == 0),
        ("not a bulk confirm (recorded late)", rs["is_bulk_confirm_all"] == 0),
        ("not under 1 minute (accidental / instant click)", ~flag(rs, "under_1min")),
        ("not over 14 days (missed click)", ~flag(rs, "over_14days")),
    ], rs)
    waterfall("revision_decisions (revision probability)", [
        ("decision recorded", rs["has_decision"] == 1),
        ("review mode (not contest/reuse)", rs["requires_review"] == 1),
        ("requested in period", ~flag(rs, "requested_before_period")),
        ("not decided on an old version / after approval", rs["decided_after_closed_or_superseded"] == 0),
    ], rs)
    t = rev["revision_turnaround_minutes"]
    waterfall("revision_times (creator rework)", [
        ("resubmitted", t.notna()),
        ("at least 1 minute", t >= 1),
        ("at most 14 days", t <= NORMAL_MAX_MIN),
    ], rev)
    return pd.DataFrame(rows)


def build_queue(sub: pd.DataFrame) -> pd.DataFrame:
    hours = pd.date_range(PERIOD_START, SNAPSHOT.floor("h"), freq="h")
    q = sub[sub["requires_review"] == 1]
    far = pd.Timestamp("2100-01-01", tz=KST)
    h = hours.values[:, None]
    st = q["submitted_at"].values[None, :]
    out = pd.DataFrame({"hour_at": hours})
    for name, col in [("queue_awaiting_any_decision", "queue_exit_any_at"),
                      ("queue_awaiting_internal_decision", "queue_exit_internal_at")]:
        en = q[col].fillna(far).values[None, :]
        out[name] = ((st <= h) & (en > h)).sum(axis=1)
    out["weekday"] = out["hour_at"].dt.dayofweek
    out["hour"] = out["hour_at"].dt.hour
    return out


def build_daily(ao, sub, rs, ev, queue) -> pd.DataFrame:
    days = pd.date_range(PERIOD_START.normalize(), SNAPSHOT.normalize(), freq="D")
    d = pd.DataFrame(index=days.strftime("%Y-%m-%d"))
    d.index.name = "date"
    by_day = lambda s: s.dropna().dt.strftime("%Y-%m-%d").value_counts()

    d["new_orders"] = by_day(ao["created_at"])
    s = sub[sub["in_period"] == 1]
    sv = s[~s["submission_ref"].str.startswith("AV")]
    for stage in ["script", "sketch", "final"]:
        for kind, label in [("new", "new"), ("resubmission", "resub")]:
            m = (sv["stage"] == stage) & (sv["submission_kind"] == kind)
            d[f"{stage}_{label}_submissions"] = by_day(sv.loc[m, "submitted_at"])
    d["agency_submissions"] = by_day(s.loc[s["submission_ref"].str.startswith("AV"), "submitted_at"])
    d["submissions_total"] = by_day(s["submitted_at"])
    dec = rs[rs["has_decision"] == 1]
    d["review_decisions_total"] = by_day(dec["review_completed_at"])
    d["review_decisions_excl_bulk"] = by_day(dec.loc[dec["is_bulk_confirm_all"] == 0, "review_completed_at"])
    d["approvals"] = by_day(dec.loc[dec["review_result"] == "approved", "review_completed_at"])
    d["revision_requests"] = by_day(dec.loc[dec["review_result"] == "revision_requested", "review_completed_at"])
    d["published"] = by_day(ev.loc[ev["event_type"] == "PUBLISHED", "event_at"])
    d["orders_final_approved"] = by_day(ao["approved_at"])
    d["orders_delivered"] = by_day(ao["delivered_at"])
    d["orders_cancelled"] = by_day(ao["cancelled_at"])
    d = d.fillna(0).astype(int)
    last = queue.assign(date=queue["hour_at"].dt.strftime("%Y-%m-%d")).groupby("date").last()
    d["review_queue_at_last_hour"] = last["queue_awaiting_any_decision"]
    d.insert(0, "weekday", pd.to_datetime(d.index).dayofweek)
    return d.reset_index()


# --------------------------------------------------------------------------- KPIs
def build_baseline(ao, rs, sub, queue, rev) -> pd.DataFrame:
    rows = []

    def add(metric, value, unit, formula, n, numerator=None, denominator=None, exclusions=None, status=None):
        if status is None:
            status = "small_sample" if n < SMALL_SAMPLE else "ok"
        rows.append(dict(metric=metric, value=None if value is None else round(float(value), 4), unit=unit,
                         formula=formula, numerator=numerator, denominator=denominator,
                         sample_size=int(n), exclusions=exclusions, status=status))

    def ratio(metric, num_mask, den_mask, formula, exclusions, unit="ratio"):
        num, den = int(num_mask.sum()), int(den_mask.sum())
        add(metric, num / den if den else None, unit, formula, den, f"{num}", f"{den}", exclusions)

    ndays = (SNAPSHOT.normalize() - PERIOD_START.normalize()).days + 1
    add("period_days", ndays, "days", "2026-07-01 ~ 2026-11-29 (KST)", ndays)
    core = ao["in_core_scope"] == 1
    add("orders_total", len(ao), "orders", "count(ad_orders)", len(ao))
    add("orders_core_review_mode", core.sum(), "orders", "matched/bid/agency, not deleted", core.sum())
    ratio("order_cancellation_rate", ao["is_deleted"] == 1, ao["order_id"].notna(),
          "Deleted(unassigned) / all orders", None)
    add("orders_open_at_snapshot", ao["is_open_at_snapshot"].sum(), "orders",
        "ContractPending/Contracting/Contracted/InProgress at snapshot", len(ao))

    s = sub[sub["in_period"] == 1]
    sr = s[s["requires_review"] == 1]
    add("submissions_in_period", len(s), "submissions", "unique submission_ref, submitted in period", len(s))
    add("submissions_in_period_review_modes", len(sr), "submissions", "same, matched/bid/agency only", len(sr),
        exclusions="contest, reuse")
    wd = s["submitted_weekday"]
    days = pd.Series(pd.date_range(PERIOD_START.normalize(), SNAPSHOT.normalize(), freq="D").dayofweek)
    add("submissions_per_weekday", (wd < 5).sum() / (days < 5).sum(), "submissions/day",
        "Mon–Fri submissions / number of Mon–Fri days", (days < 5).sum(), f"{(wd < 5).sum()}", f"{(days < 5).sum()}")
    add("submissions_per_weekend_day", (wd >= 5).sum() / (days >= 5).sum(), "submissions/day",
        "Sat–Sun submissions / number of Sat–Sun days", (days >= 5).sum(), f"{(wd >= 5).sum()}", f"{(days >= 5).sum()}")
    ratio("resubmission_share", s["submission_kind"] == "resubmission", s["submission_ref"].notna(),
          "resubmissions / submissions in period", None)
    ratio("batch_arrival_share", s.groupby(["campaign_id", "stage"])["submitted_at"].diff()
          .dt.total_seconds().le(BATCH_WINDOW_MIN * 60), s["submission_ref"].notna(),
          "arrivals within 60 min of the previous one in the same campaign and stage / arrivals", None)

    dec = rs[rs["has_decision"] == 1]
    add("review_decisions_total", len(dec), "decisions", "review rows with a decision time", len(dec))
    ratio("bulk_confirm_share", dec["is_bulk_confirm_all"] == 1, dec["review_id"].notna(),
          "staff_confirm_match_all decisions / decisions", None)
    ratio("internal_decision_share", dec["reviewer_type"] == "internal", dec["review_id"].notna(),
          "internal decisions / decisions", None)

    st = rs[rs["use_for_service_time"] == 1]
    excl_st = "no decision, contest/reuse, requested before period, bulk confirm, decided after supersede/approval"
    for label, part in [("all", st), ("internal", st[st["reviewer_type"] == "internal"]),
                        ("advertiser", st[st["reviewer_type"] == "advertiser"])]:
        x = part["review_elapsed_minutes"]
        add(f"review_elapsed_median_min_{label}", x.median(), "minutes", "median(decision - request)", len(x),
            exclusions=excl_st)
        if label == "all":
            add("review_elapsed_mean_min_all", x.mean(), "minutes", "mean(decision - request)", len(x),
                exclusions=excl_st)
            add("review_elapsed_p90_min_all", x.quantile(0.9), "minutes", "p90(decision - request)", len(x),
                exclusions=excl_st)
    ratio("decision_within_48h_rate", st["decided_within_48h"] == 1, st["review_id"].notna(),
          "decisions made within 48 h of request / eligible decisions", excl_st)
    sn = rs[rs["use_for_service_time_normal"] == 1]
    excl_sn = excl_st + ", under 1 min, over 14 days"
    x = sn["review_elapsed_minutes"]
    for stat, v in [("median", x.median()), ("mean", x.mean()), ("p90", x.quantile(0.9))]:
        add(f"review_elapsed_{stat}_min_normal", v, "minutes", f"{stat}(decision - request), normal sample",
            len(x), exclusions=excl_sn)
    ratio("decision_within_48h_rate_normal", sn["decided_within_48h"] == 1, sn["review_id"].notna(),
          "decisions made within 48 h of request / normal-sample decisions", excl_sn)
    fs = sr[sr["first_decision_at"].notna() & (sr["first_decision_is_bulk"] == 0)]
    ratio("first_decision_within_48h_rate", fs["first_decision_within_48h"] == 1, fs["submission_ref"].notna(),
          "submissions whose first decision came within 48 h / decided submissions",
          "contest/reuse, undecided, first decision was a bulk confirm")

    rp = rs[rs["use_for_revision_prob"] == 1]
    excl_rp = "no decision, contest/reuse, requested before period, decided after supersede/approval"
    ratio("revision_prob_per_decision", rp["review_result"] == "revision_requested", rp["review_id"].notna(),
          "revision_requested / eligible decisions", excl_rp)
    for stage in ["script", "sketch", "final"]:
        p = rp[rp["stage"] == stage]
        ratio(f"revision_prob_per_decision_{stage}", p["review_result"] == "revision_requested",
              p["review_id"].notna(), f"revision_requested / eligible decisions ({stage})", excl_rp)
    for side in ["internal", "advertiser"]:
        p = rp[rp["reviewer_type"] == side]
        ratio(f"revision_prob_per_decision_{side}", p["review_result"] == "revision_requested",
              p["review_id"].notna(), f"revision_requested / eligible decisions ({side})", excl_rp)
    ds = sr[sr["n_decisions"] > 0]
    ratio("submission_revision_rate", ds["any_revision_requested"] == 1, ds["submission_ref"].notna(),
          "submissions with ≥1 revision request / decided submissions", "contest/reuse, undecided")
    lt_scope = core & (ao["started_before_period"] == 0)
    ratio("orders_with_revision_share", ao.loc[lt_scope, "revision_count"] >= 1, lt_scope[lt_scope],
          "core orders with revision_count ≥ 1 / core orders", "deleted, contest/reuse, started before period")

    t = rev["revision_turnaround_minutes"].dropna()
    add("revision_turnaround_median_min", t.median(), "minutes", "median(resubmission - revision request)", len(t))
    add("revision_turnaround_mean_min", t.mean(), "minutes", "mean(resubmission - revision request)", len(t))
    ratio("revision_resubmitted_rate", rev["resubmitted"] == 1, rev["review_id"].notna(),
          "revision requests followed by a resubmission / revision requests", None)
    tn = rev.loc[rev["use_for_turnaround_normal"] == 1, "revision_turnaround_minutes"]
    add("revision_turnaround_median_min_normal", tn.median(), "minutes", "median, 1 min ≤ turnaround ≤ 14 days",
        len(tn), exclusions="not resubmitted, under 1 min, over 14 days")
    add("revision_turnaround_mean_min_normal", tn.mean(), "minutes", "mean, 1 min ≤ turnaround ≤ 14 days",
        len(tn), exclusions="not resubmitted, under 1 min, over 14 days")

    qa = queue["queue_awaiting_any_decision"]
    for stat, v in [("mean", qa.mean()), ("median", qa.median()), ("p90", qa.quantile(0.9)), ("max", qa.max())]:
        add(f"queue_awaiting_any_{stat}", v, "submissions", f"{stat} of hourly snapshots", len(qa),
            exclusions="contest, reuse")
    add("queue_awaiting_internal_mean", queue["queue_awaiting_internal_decision"].mean(), "submissions",
        "mean of hourly snapshots", len(qa), exclusions="contest, reuse")

    for col, label in [("lead_h_created_to_final_approved", "created_to_final_approved"),
                       ("lead_h_created_to_delivered", "created_to_delivered"),
                       ("lead_h_created_to_published", "created_to_published")]:
        x = ao.loc[lt_scope, col].dropna()
        add(f"lead_time_median_h_{label}", x.median(), "hours", f"median({label.replace('_to_', ' → ')})",
            len(x), exclusions="deleted, contest/reuse, started before period, event missing")
    x = ao.loc[lt_scope & (ao["completion_time_reliable"] == 1), "lead_h_created_to_final_approved"].dropna()
    add("lead_time_median_h_created_to_final_approved_reliable", x.median(), "hours",
        "median(created → final approved), final approval not a bulk confirm", len(x),
        exclusions="as above + final approval by bulk confirm")
    ot = ao.loc[core, "is_on_time_final"].dropna()
    ratio("on_time_rate_final_deadline", ot == 1, ot.notna(),
          "completed ≤ allowed final deadline / orders with both", "deleted, contest/reuse, deadline or completion missing")
    ot2 = ao.loc[core & (ao["final_approval_by_bulk"] == 0), "is_on_time_final"].dropna()
    ratio("on_time_rate_final_deadline_excl_bulk", ot2 == 1, ot2.notna(),
          "same, orders whose final approval was not a bulk confirm",
          "as above + final approval by bulk confirm (completion time recorded late)")
    late = ao.loc[core & (ao["is_on_time_final"] == 0), "delay_hours_final"]
    add("delay_hours_mean_when_late", late.mean(), "hours", "mean(delay) over late orders", len(late))
    oa = ao.loc[core, "is_on_time_final_by_first_final_submission"].dropna()
    ratio("on_time_rate_first_final_submission_asset", oa == 1, oa.notna(),
          "first final submission ≤ delivery deadline / asset orders with both", "pa orders, missing")
    ratio("final_approval_by_bulk_share", ao.loc[core, "final_approval_by_bulk"] == 1, core[core],
          "core orders whose final approval was a bulk confirm / core orders", None)

    for metric, why in [("creator_acceptance_time", "accepted_at not recorded"),
                        ("active_review_minutes", "active work time not recorded"),
                        ("review_wait_before_start", "review_started_at not recorded"),
                        ("original_deadline_adherence", "deadline change history not recorded")]:
        add(metric, None, None, why, 0, status="not_extractable")
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- validation
STATS = ["n", "mean", "std", "median", "min", "max", "p25", "p75", "p90", "p95"]


def describe(x: pd.Series) -> dict:
    x = x.dropna().astype(float)
    return dict(n=len(x), mean=x.mean(), std=x.std(), median=x.median(), min=x.min(), max=x.max(),
                p25=x.quantile(.25), p75=x.quantile(.75), p90=x.quantile(.9), p95=x.quantile(.95))


def validate(ao, rs, inter, rev, queue, sub) -> pd.DataFrame:
    ref = pd.read_csv(HERE / "descriptive_statistics.csv", encoding=ENC, dtype={"group": str})
    ours = {}

    st = rs[rs["use_for_service_time"] == 1]
    ours[("review_elapsed_minutes", "all", "all")] = describe(st["review_elapsed_minutes"])
    for col in ["stage", "reviewer_type", "campaign_mode", "reviewer_id", "content_type"]:
        for k, part in st.groupby(col):
            ours[("review_elapsed_minutes", col, str(k))] = describe(part["review_elapsed_minutes"])
    for (a, b), part in st.groupby(["stage", "review_kind"]):
        ours[("review_elapsed_minutes", "stage×review_kind", f"{a}×{b}")] = describe(part["review_elapsed_minutes"])
    for (a, b), part in st.groupby(["stage", "reviewer_type"]):
        ours[("review_elapsed_minutes", "stage×reviewer_type", f"{a}×{b}")] = describe(part["review_elapsed_minutes"])

    t = rev[rev["revision_turnaround_minutes"].notna()]
    ours[("revision_turnaround_minutes", "all", "all")] = describe(t["revision_turnaround_minutes"])
    for col in ["stage", "reviewer_type"]:
        for k, part in t.groupby(col):
            ours[("revision_turnaround_minutes", col, k)] = describe(part["revision_turnaround_minutes"])

    ours[("interarrival_minutes", "all", "all")] = describe(inter["interarrival_minutes_all"])
    for k, part in inter.groupby("stage"):
        ours[("interarrival_minutes", "stage", k)] = describe(part["interarrival_minutes_same_stage"])
    for k, part in inter.groupby("submission_kind"):
        ours[("interarrival_minutes", "submission_kind", k)] = describe(part["interarrival_minutes_same_kind"])

    lt = ao[(ao["in_core_scope"] == 1) & (ao["started_before_period"] == 0)]
    for name, col in [("lead_time_hours_created_to_final_approved", "lead_h_created_to_final_approved"),
                      ("lead_time_hours_first_submit_to_final_approved", "lead_h_first_submit_to_final_approved"),
                      ("lead_time_hours_created_to_delivered", "lead_h_created_to_delivered"),
                      ("lead_time_hours_created_to_published", "lead_h_created_to_published"),
                      ("lead_time_hours_final_approved_to_published", "lead_h_final_approved_to_published")]:
        ours[(name, "all", "all")] = describe(lt[col])

    for h, part in queue.groupby("hour"):
        ours[("review_queue_length", "hour_of_day", f"{h:02d}")] = describe(part["queue_awaiting_any_decision"])

    names = ["월", "화", "수", "목", "금", "토", "일"]
    for wd, n in inter["submitted_weekday"].value_counts().items():
        ours[("submissions_per_day_by_weekday", "weekday", names[wd])] = {"n": n}
    for k, n in lt["revision_count"].value_counts().items():
        ours[("orders_by_revision_count", "revision_count", str(k))] = {"n": n}
    dec = rs[(rs["has_decision"] == 1) & rs["reviewer_id"].notna() & ~flag(rs, "requested_before_period")]
    for (rid, rt), n in dec.groupby(["reviewer_id", "reviewer_type"]).size().items():
        ours[("review_decisions_by_reviewer", "reviewer_id", f"{rid}({rt})")] = {"n": n}
    ours[("submissions_per_campaign_stage", "all", "all")] = describe(
        sub[sub["in_period"] == 1].groupby(["campaign_id", "stage"]).size())

    rows = []
    for _, r in ref.iterrows():
        key = (r["metric"], r["group_by"], str(r["group"]))
        if key not in ours:
            continue
        mine = ours[key]
        for stat in STATS:
            if stat not in mine or pd.isna(r.get(stat)):
                continue
            a, b = float(r[stat]), float(mine[stat])
            diff = b - a
            tol = max(0.01, 0.005 * abs(a))
            rows.append(dict(metric=key[0], group_by=key[1], group=key[2], stat=stat, reference=a,
                             recomputed=round(b, 4), abs_diff=round(diff, 4), match=int(abs(diff) <= tol)))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- main
def main() -> None:
    OUT.mkdir(exist_ok=True)
    ao = clean_orders(read_raw("ad_orders.csv"))
    ev = clean_events(read_raw("event_logs.csv"))
    rs = clean_reviews(read_raw("review_sessions.csv"), ao)
    sub = build_submissions(rs, ev)
    inter = build_interarrival(sub)
    service = build_service_times(rs)
    rev = build_revision_times(rs)
    queue = build_queue(sub)
    daily = build_daily(ao, sub, rs, ev, queue)
    base = build_baseline(ao, rs, sub, queue, rev)
    val = validate(ao, rs, inter, rev, queue, sub)
    excl = build_exclusion_summary(rs, rev)

    # Integrity checks on what was built.
    assert ao["order_id"].is_unique and rs["review_id"].is_unique and ev["event_id"].is_unique
    assert len(sub) == rs["submission_ref"].nunique()
    assert set(rs["order_id"]) <= set(ao["order_id"])
    assert (sub["first_decision_at"].dropna() >= sub.loc[sub["first_decision_at"].notna(), "submitted_at"]).all()
    assert daily["submissions_total"].sum() == len(inter)

    print("processed/")
    write(ao, "ad_orders_clean.csv")
    write(rs, "review_sessions_clean.csv")
    write(ev, "event_logs_clean.csv")
    write(sub, "submissions.csv")
    write(inter, "interarrival_times.csv")
    write(service, "service_times.csv")
    write(rev, "revision_times.csv")
    write(daily, "daily_arrivals.csv")
    write(queue, "queue_length_hourly.csv")
    write(base, "baseline_performance.csv")
    write(val, "validation_vs_descriptive.csv")
    # Normal samples: only rows whose timestamps look like real review / rework times.
    (OUT / "normal").mkdir(exist_ok=True)
    print("processed/normal/")
    write(service[service["use_for_service_time_normal"] == 1], "normal/service_times.csv")
    write(service[service["use_for_revision_prob"] == 1], "normal/revision_decisions.csv")
    write(rev[rev["use_for_turnaround_normal"] == 1], "normal/revision_times.csv")
    write(excl, "normal/exclusion_summary.csv")
    bad = val[val["match"] == 0]
    print(f"validation: {val['match'].sum()}/{len(val)} statistics match descriptive_statistics.csv")
    if len(bad):
        print(bad.groupby(["metric", "group_by"]).size().to_string())


if __name__ == "__main__":
    main()
