"""Event-scheduling discrete-event simulation of Manjeso's creative-review desk.

Entities: uploads (submissions) of class "conti" (script/sketch) or "final".
Each upload notifies the advertiser and Manjeso's internal queue at the same time.
  * conti: the stage is decided by whichever side decides first (single-approval rule). If the
    advertiser decides first, the upload leaves the internal queue (observed in 190/190 cases).
  * final: the stage is decided when Manjeso has confirmed and, if the advertiser responds, the
    advertiser has decided too.
Reviewers do not watch the queue continuously. During a shift they hold "sittings": at shift start
and then after a random gap, a reviewer clears the queue in FIFO order (handling time per item);
some uploads are put on hold (they need a longer look or a discussion) and only become eligible
for a decision after a random (Gamma) hold time; the others are decided at the next sitting. Unpaid informal checks happen
on some weekday evenings and weekend days, as observed, and handle the observed number of items.

Events: ARRIVE, ADVERTISER, SHIFT_START, SHIFT_END, SITTING, DONE, INFORMAL, SNAPSHOT.
Time unit: minutes; t = 0 is Monday 00:00 of week 0.
"""
import heapq
import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

MIN_DAY, MIN_WEEK = 1440, 10080
ARRIVE, ADVERTISER, SHIFT_START, SHIFT_END, SITTING, DONE, INFORMAL, SNAPSHOT = range(8)
INF = math.inf


@dataclass
class Params:
    """Calibrated and assumed behaviour; defaults are overwritten from results/calibration.json."""
    gap_mean_h: float = 2.0        # mean gap between a reviewer's sittings on shift (calibrated)
    gap_shape: float = 2.0         # Gamma shape of that gap (assumed)
    hold_p: float = 0.3            # share of conti uploads put on hold (calibrated)
    hold_p_final: float = 0.3      # share of final uploads put on hold (calibrated)
    hold_mean_h: float = 48.0      # mean hold time, calendar hours (calibrated)
    hold_shape: float = 1.0        # Gamma shape of the hold time; 1 = exponential (calibrated)
    volume: float = 1.0            # arrival-rate multiplier (sensitivity)
    handling_mean_min: float = 35.0  # mean reviewer time per upload (company fact; Gamma shape from data)
    effort: float = 1.0            # handling-time multiplier on top of that mean (sensitivity)
    adv_delay: float = 1.0         # advertiser-delay multiplier (sensitivity)
    adv_respond: float = 1.0       # advertiser response-probability multiplier (sensitivity)
    informal: bool = True          # unpaid evening/weekend checks continue


@dataclass
class Upload:
    t: float
    final: bool
    adv_t: float          # absolute time of the advertiser decision, INF if none
    handling: float       # minutes of reviewer handling
    hold_until: float     # earliest time Manjeso can decide (t if not on hold)
    internal_t: float = INF
    decided_t: float = INF
    removed: bool = False  # left the internal queue (advertiser decided a conti upload first)


@dataclass
class Reviewer:
    idx: int
    rng: np.random.Generator = None
    on_shift: bool = False
    shift_end: float = 0.0
    in_sitting: bool = False
    busy: bool = False
    informal: bool = False
    busy_min: float = 0.0


# ----------------------------------------------------------------------------- random inputs (CRN)
def draw_inputs(inp, params, weeks, seed):
    """Everything random that does not depend on the policy, so all policies share it (CRN)."""
    ss = np.random.SeedSequence(seed)
    r_arr, r_adv, r_hand, r_def, r_inf, r_sit = (np.random.default_rng(s) for s in ss.spawn(6))
    a = inp["arrivals"]
    p_day = np.array(a["p_day"])
    p_hour = {False: np.array(a["p_hour_weekday"]), True: np.array(a["p_hour_weekend"])}
    weekly = np.array(a["weekly_batches"], dtype=float)
    mult = weekly / weekly.mean()
    templates = a["templates"]
    base = a["batches_per_week"] * params.volume

    times, finals = [], []
    for w in range(weeks):
        m = mult[r_arr.integers(len(mult))]
        for d in range(7):
            ph = p_hour[d >= 5]
            for h in range(24):
                lam = base * m * p_day[d] * ph[h]
                for _ in range(r_arr.poisson(lam)):
                    t0 = w * MIN_WEEK + d * MIN_DAY + (h + r_arr.random()) * 60
                    tp = templates[r_arr.integers(len(templates))]
                    for off in tp["offsets"]:
                        times.append(t0 + off)
                        finals.append(bool(tp["final"]))
    order = np.argsort(times, kind="stable")
    times = np.asarray(times)[order]
    finals = np.asarray(finals)[order]

    adv = inp["advertiser"]
    delays = {k: np.asarray(v) for k, v in adv["delays_min"].items()}
    hf = inp["handling"]["fits"]["gamma"]["params"]  # (shape, loc, scale)
    ups = []
    for t, fin in zip(times, finals):
        day, minute = int(t // MIN_DAY), t % MIN_DAY
        wd, hr = day % 7, minute / 60
        b = "weekend" if wd >= 5 else ("weekday_office" if 10 <= hr < 19 else "weekday_off")
        p = min(1.0, adv["p_respond"]["final" if fin else "conti"] * params.adv_respond)
        u_resp, u_delay = r_adv.random(), r_adv.random()
        dl = delays[b][int(u_delay * len(delays[b]))] * params.adv_delay
        adv_t = t + dl if u_resp < p else INF
        handling = r_hand.gamma(hf[0], params.handling_mean_min / hf[0]) * params.effort
        u_hold, u_len = r_def.random(), r_def.gamma(params.hold_shape, 1.0 / params.hold_shape)
        hold = u_len * params.hold_mean_h * 60 if u_hold < (params.hold_p_final if fin else params.hold_p) else 0.0
        ups.append(Upload(t=t, final=fin, adv_t=adv_t, handling=handling, hold_until=t + hold))

    inf_times = []
    infm = inp["informal"]
    ev, we = np.asarray(infm["evening_start_min"]), np.asarray(infm["weekend_start_min"])
    ev_k, we_k = np.asarray(infm["evening_items"]), np.asarray(infm["weekend_items"])
    for day in range(weeks * 7):
        wd = day % 7
        u, v, k = r_inf.random(), r_inf.random(), r_inf.random()
        if wd < 5 and u < infm["p_evening"]:
            inf_times.append((day * MIN_DAY + ev[int(v * len(ev))], int(ev_k[int(k * len(ev_k))])))
        elif wd >= 5 and u < infm["p_weekend"]:
            inf_times.append((day * MIN_DAY + we[int(v * len(we))], int(we_k[int(k * len(we_k))])))
    sit_seeds = r_sit.integers(2**32, size=8)
    return ups, inf_times, sit_seeds


# ----------------------------------------------------------------------------- engine
def simulate(inp, policy, params, seed, warmup_w, measure_w, drain_w, trace=None, inputs=None):
    weeks = warmup_w + measure_w + drain_w
    ups, inf_times, sit_seeds = inputs if inputs is not None else draw_inputs(inp, params, weeks, seed)
    t_lo, t_hi = warmup_w * MIN_WEEK, (warmup_w + measure_w) * MIN_WEEK
    fixed = policy.get("fixed_checks", False)
    every = policy.get("check_every_h", 2) * 60

    ev, seq = [], 0

    def push(t, kind, *payload):
        nonlocal seq
        heapq.heappush(ev, (t, seq, kind, payload))
        seq += 1

    revs = [Reviewer(i, rng=np.random.default_rng(sit_seeds[i])) for i in range(len(policy["shifts"]))]
    for r in revs:
        for w in range(weeks):
            for days, start, end in policy["shifts"][r.idx]:
                for d in days:
                    base = w * MIN_WEEK + d * MIN_DAY
                    push(base + start * 60, SHIFT_START, r.idx, base + end * 60)
                    push(base + end * 60, SHIFT_END, r.idx)
                    if fixed:  # reviewers stagger their check times
                        off = (r.idx * every / len(revs))
                        k = start * 60 + off
                        while k < end * 60:
                            push(base + k, SITTING, r.idx)
                            k += every
    informal = Reviewer(-1, informal=True)
    informal_left = [0]   # items the current informal check will still handle
    if params.informal:
        for t, k in inf_times:
            push(t, INFORMAL, k)
    for i, u in enumerate(ups):
        push(u.t, ARRIVE, i)
        if u.adv_t < INF:
            push(u.adv_t, ADVERTISER, i)
    for w in range(warmup_w, warmup_w + measure_w):
        push(w * MIN_WEEK + 10 * 60, SNAPSHOT)

    queue, deferred = deque(), []
    stats = dict(monday_backlog=[], paid_min=0.0, informal_sittings=0, informal_items=0, paid_items=0)
    for r in revs:
        for days, start, end in policy["shifts"][r.idx]:
            stats["paid_min"] += len(days) * (end - start) * 60 * measure_w

    def log(*a):
        if trace is not None:
            trace.append(a)

    def decide(u, now):
        if u.final:
            if u.internal_t < INF and (u.adv_t == INF or u.adv_t <= now):
                u.decided_t = min(u.decided_t, now)
        else:
            u.decided_t = min(u.decided_t, now)

    def release_deferred():
        """Deferred items return to the queue once nobody is in a sitting (so they wait for the next one)."""
        if informal.in_sitting or any(x.in_sitting for x in revs):
            return
        while deferred:
            queue.append(deferred.pop(0))

    def start_next(r, now):
        if r.informal:
            informal_left[0] -= 1   # an informal check handles a limited number of items
        while queue and not (r.informal and informal_left[0] < 0):
            i = queue.popleft()
            u = ups[i]
            if u.removed or u.internal_t < INF:
                continue
            if u.hold_until > now:            # on hold: retried at a later sitting
                deferred.append(i)
                continue
            r.busy = True
            if t_lo <= now < t_hi:
                r.busy_min += u.handling
            push(now + u.handling, DONE, r.idx, i)
            log(now, "start", r.idx, i)
            return
        r.busy, r.in_sitting = False, False
        release_deferred()
        if not r.informal and r.on_shift and not fixed:
            gap = r.rng.gamma(params.gap_shape, params.gap_mean_h * 60 / params.gap_shape)
            if now + gap < r.shift_end:
                push(now + gap, SITTING, r.idx)
        log(now, "sitting_end", r.idx)

    def rev(idx):
        return informal if idx == -1 else revs[idx]

    end_time = weeks * MIN_WEEK
    while ev:
        now, _, kind, p = heapq.heappop(ev)
        if now > end_time:
            break
        if kind == ARRIVE:
            queue.append(p[0])
            log(now, "arrive", p[0])
        elif kind == ADVERTISER:
            u = ups[p[0]]
            if not u.final and u.internal_t == INF:
                u.removed = True              # conti decided by the advertiser first
            decide(u, now)
            log(now, "advertiser", p[0])
        elif kind == SHIFT_START:
            r = revs[p[0]]
            r.on_shift, r.shift_end = True, p[1]
            if not fixed and not r.in_sitting:
                push(now, SITTING, r.idx)
        elif kind == SHIFT_END:
            revs[p[0]].on_shift = False
        elif kind == SITTING:
            r = revs[p[0]]
            if r.on_shift and not r.in_sitting:
                r.in_sitting = True
                log(now, "sitting", r.idx)
                start_next(r, now)
        elif kind == INFORMAL:
            if not informal.in_sitting:
                informal.in_sitting = True
                informal_left[0] = p[0]
                if t_lo <= now < t_hi:
                    stats["informal_sittings"] += 1
                log(now, "informal", -1)
                start_next(informal, now)
        elif kind == DONE:
            r = rev(p[0])
            u = ups[p[1]]
            u.internal_t = now
            if t_lo <= u.t < t_hi:
                stats["informal_items" if r.informal else "paid_items"] += 1
            decide(u, now)
            log(now, "done", p[0], p[1])
            if r.informal or r.on_shift:
                start_next(r, now)
            else:
                r.busy, r.in_sitting = False, False
                release_deferred()
        elif kind == SNAPSHOT:
            stats["monday_backlog"].append(sum(1 for i in queue if not ups[i].removed and ups[i].internal_t == INF))

    stats["busy_min"] = sum(r.busy_min for r in revs)
    return ups, stats, (t_lo, t_hi)


# ----------------------------------------------------------------------------- measures
def measures(ups, stats, window, sla_h=48):
    t_lo, t_hi = window
    m = [u for u in ups if t_lo <= u.t < t_hi]
    dec = np.array([u.decided_t - u.t for u in m]) / 60
    fin = np.array([u.final for u in m])
    arr_t = np.array([u.t for u in m])
    wd = (arr_t // MIN_DAY).astype(int) % 7
    hr = (arr_t % MIN_DAY) / 60
    off = (wd >= 5) | (hr < 10) | (hr >= 19)
    internal = [u for u in m if u.internal_t < INF]
    iw = np.array([u.internal_t - u.t for u in internal])
    ok = (iw >= 1) & (iw <= 14 * MIN_DAY)
    iw_norm = iw[ok] / 60
    ifin = np.array([u.final for u in internal])[ok]
    it = np.array([u.internal_t for u in internal])
    iwd, ihr = (it // MIN_DAY).astype(int) % 7, (it % MIN_DAY) / 60
    conti = ~fin
    conti_dec = dec[conti]
    conti_internal_first = np.array([u.internal_t <= u.adv_t for u in m if not u.final])
    q = lambda x, p: float(np.quantile(x, p)) if len(x) else float("nan")
    return dict(
        n=len(m),
        within_sla=float(np.mean(dec <= sla_h)),
        within_24h=float(np.mean(dec <= 24)),
        mean_h=float(np.mean(dec)), p90_h=q(dec, .9),
        within_sla_conti=float(np.mean(conti_dec <= sla_h)), within_sla_final=float(np.mean(dec[fin] <= sla_h)),
        within_sla_offhours=float(np.mean(dec[off] <= sla_h)), within_sla_office=float(np.mean(dec[~off] <= sla_h)),
        conti_within_24h=float(np.mean(conti_dec <= 24)), conti_median_h=q(conti_dec, .5), conti_p90_h=q(conti_dec, .9),
        conti_internal_first=float(np.mean(conti_internal_first)),
        internal_wait_p25=q(iw_norm, .25), internal_wait_p50=q(iw_norm, .5), internal_wait_p75=q(iw_norm, .75),
        internal_wait_p90=q(iw_norm, .9), internal_wait_mean=float(np.mean(iw_norm)),
        **{f"internal_wait_{c}_p{int(pp * 100)}": q(iw_norm[sel], pp)
           for c, sel in (("conti", ~ifin), ("final", ifin)) for pp in (.25, .5, .75, .9)},
        internal_share_official=float(np.mean((iwd < 5) & (ihr >= 10) & (ihr < 19))),
        internal_share_evening=float(np.mean((iwd < 5) & (ihr >= 19))),
        internal_share_weekend=float(np.mean(iwd >= 5)),
        monday_backlog=float(np.mean(stats["monday_backlog"])) if stats["monday_backlog"] else float("nan"),
        utilisation=stats["busy_min"] / stats["paid_min"] if stats["paid_min"] else float("nan"),
        informal_item_share=stats["informal_items"] / max(1, stats["informal_items"] + stats["paid_items"]),
        paid_hours_per_week=stats["paid_min"] / 60 / ((t_hi - t_lo) / MIN_WEEK),
        undecided=int(np.sum(~np.isfinite(dec))),
    )


# ----------------------------------------------------------------------------- hand trace
def hand_trace():
    """Tiny deterministic scenario that exercises every event; asserts the expected state changes."""
    inp = dict(informal=dict(p_evening=0, p_weekend=0, evening_start_min=[0], weekend_start_min=[0]))
    p = Params(gap_mean_h=1.0, informal=False)
    ups = [Upload(t=9 * 60, final=False, adv_t=INF, handling=10, hold_until=9 * 60),  # waits for 10:00 sitting
           Upload(t=10 * 60 + 5, final=False, adv_t=10 * 60 + 8, handling=10, hold_until=0),  # advertiser first
           Upload(t=10 * 60 + 6, final=True, adv_t=13 * 60, handling=10, hold_until=10 * 60 + 30),  # on hold; final waits adv
           Upload(t=18 * 60 + 55, final=False, adv_t=INF, handling=10, hold_until=0)]  # arrives near shift end
    pol = dict(shifts=[[((0,), 10, 19)]])
    trace = []
    simulate(inp, pol, p, 0, 0, 1, 0, trace=trace, inputs=(ups, [], [7] * 8))
    u0, u1, u2, u3 = ups
    assert u0.internal_t == 10 * 60 + 10 and u0.decided_t == u0.internal_t, "upload 0 served at the 10:00 sitting"
    assert u1.removed and u1.decided_t == 10 * 60 + 8 and u1.internal_t == INF, "advertiser decided upload 1 first"
    assert u2.internal_t > 10 * 60 + 30, "upload 2 decided only after its hold ends"
    assert u2.decided_t == max(u2.internal_t, 13 * 60), "final decided when both sides are done"
    assert u3.internal_t > 18 * 60 + 55
    return trace


if __name__ == "__main__":
    tr = hand_trace()
    for row in tr[:12]:
        print(row)
    print("hand trace passed")
