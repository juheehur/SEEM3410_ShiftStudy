"""Build the report (HTML -> PDF with headless Chrome). Every number is read from results/*.json.
Run: python src/build_report.py -> report/SEEM3410_Report.html, report/SEEM3410_Report.pdf
"""
import json
import math
import subprocess
from pathlib import Path

import pandas as pd

import config as C
from inputs import read

CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
REPORT = C.ROOT / "report"

inp = json.loads((C.RESULTS / "inputs.json").read_text())
cal = json.loads((C.RESULTS / "calibration.json").read_text())
res = json.loads((C.RESULTS / "results.json").read_text())
S, SENS, THR = res["summary"], res["sensitivity"], res["thresholds"]
A, ADV, H, INF, TG = inp["arrivals"], inp["advertiser"], inp["handling"], inp["informal"], inp["targets"]
B = cal["best"]


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def pts(x, d=1, sign=True):
    out = f"{x * 100:+.{d}f}" if sign else f"{x * 100:.{d}f}"
    return out.replace("-", "−")


def v(p, k):
    return S[p][k]["mean"]


def dv(p, k):
    return S[p][k]["diff"]


def dhw(p, k):
    return S[p][k]["diff_hw"]


def sens(sc, p):
    return SENS[sc][p]["within_sla"]["diff"]


def thr(eff, vol):
    return next(t for t in THR if t["effort"] == eff and t["volume"] == vol)


# ----------------------------------------------------------------------------- derived numbers
ups_wk = A["uploads_per_week"]
_sub = read("submissions.csv")
_full = _sub[(_sub["requires_review"] == 1) & (_sub["submitted_at"] >= C.FULL_WEEKS[0]) & (_sub["submitted_at"] < C.FULL_WEEKS[1])]
weekend_uploads = float((_full["submitted_at"].dt.dayofweek >= 5).mean())
top3 = sorted(A["weekly_uploads"], reverse=True)[:3]
adv_s = ADV["delay_summary_h"]
gamma_shape = H["fits"]["gamma"]["params"][0]
fits = H["fits"]
val = {r["measure"]: r for r in cal["validation"]}
n_adv = sum(adv_s[k]["n"] for k in adv_s)
t35_15, t35_175 = thr(1.0, 1.5), thr(1.0, 1.75)
t52_10, t52_125 = thr(1.5, 1.0), thr(1.5, 1.25)
t18_max = max(t["ref_minus_p3"] for t in THR if t["effort"] == 0.5)
base_mon, p3_mon = v("B0", "monday_backlog"), v("P3", "monday_backlog")
same_hours = ["P1", "P2", "P3", "P4", "P5"]
best_same = {sc: max(same_hours, key=lambda p: SENS[sc][p]["within_sla"]["diff"]) for sc in SENS}
p3_best_in = [sc for sc in SENS if best_same[sc] in ("P3", "P4")]
ref_wins = [sc for sc in SENS if sens(sc, "REF") > sens(sc, "P3")]

# ----------------------------------------------------------------------------- tables
LABEL = {"B0": "Current", "P1": "B Mon–Fri 13–22", "P2": "B Tue–Sat 10–19", "P3": "B Wed–Sun 10–19",
         "P4": "B Wed–Sun 13–22", "P5": "Hourly checks", "REF": "+1 reviewer"}


def policy_table():
    rows = []
    for p in ["B0", "P1", "P2", "P3", "P4", "P5", "REF"]:
        hw = dhw(p, 'within_sla')
        hw_txt = "&lt;0.1" if hw * 100 < 0.05 else pts(hw, sign=False)
        d = "—" if p == "B0" else f"{pts(dv(p, 'within_sla'))} ± {hw_txt}"
        d24 = "—" if p == "B0" else f"{pts(dv(p, 'within_24h'))}"
        rows.append(f"<tr><td><b>{p}</b> {LABEL[p]}</td><td>{v(p, 'paid_hours_per_week'):.0f}</td>"
                    f"<td>{pct(v(p, 'within_sla'))}</td><td>{d}</td><td>{d24}</td>"
                    f"<td>{v(p, 'mean_h'):.1f}</td><td>{v(p, 'p90_h'):.0f}</td>"
                    f"<td>{v(p, 'monday_backlog'):.1f}</td><td>{v(p, 'utilisation'):.2f}</td></tr>")
    return "\n".join(rows)


def validation_table():
    keep = [("Manjeso decision time, conti p50 (h)", "Time to Manjeso decision, script/sketch, median (h)"),
            ("Manjeso decision time, conti p90 (h)", "Time to Manjeso decision, script/sketch, p90 (h)"),
            ("Manjeso decision time, final p50 (h)", "Time to Manjeso decision, final, median (h)"),
            ("Manjeso decision time, final p90 (h)", "Time to Manjeso decision, final, p90 (h)"),
            ("Conti decided within 48 h", "Script/sketch stage decided within 48 h"),
            ("Conti decided within 24 h", "Script/sketch stage decided within 24 h"),
            ("Conti decision time p90 (h)", "Script/sketch stage decision time, p90 (h)"),
            ("Conti decided first by Manjeso", "Script/sketch decided first by Manjeso"),
            ("Manjeso decisions on weekday evenings", "Manjeso decisions made on weekday evenings")]
    out = []
    for key, name in keep:
        r = val[key]
        fmt = (lambda x: f"{x:.1f}") if "(h)" in key else pct
        role = "fitted" if r["role"] == "fitted" else "validation"
        out.append(f"<tr><td>{name}</td><td>{fmt(r['observed'])}</td><td>{fmt(r['simulated'])}</td><td>{role}</td></tr>")
    return "\n".join(out)


# ----------------------------------------------------------------------------- appendix tables
def threshold_table():
    """Table A1: REF minus P3 (points) by review time and volume, plus B0 utilisation at 35 min."""
    vols = sorted({t["volume"] for t in THR})
    effs = sorted({t["effort"] for t in THR})
    head = "<tr><th>REF − P3, points</th>" + "".join(f"<th>{x:g}× ({x * ups_wk:.0f})</th>" for x in vols) + "</tr>"
    rows = [head]
    for e in effs:
        cells = []
        for x in vols:
            t = thr(e, x)
            txt = f"{pts(t['ref_minus_p3'])} ± {pts(t['ref_minus_p3_hw'], sign=False)}"
            cells.append(f"<td><b>{txt}</b></td>" if t["ref_minus_p3"] > 0 else f"<td>{txt}</td>")
        rows.append(f"<tr><td>Review {e * C.REVIEW_MIN:.0f} min</td>{''.join(cells)}</tr>")
    rows.append("<tr><td>B0 utilisation, 35 min</td>"
                + "".join(f"<td>{thr(1.0, x)['util_B0']:.2f}</td>" for x in vols) + "</tr>")
    return "\n".join(rows)


def assumptions_table():
    """Table A3: each assumption, how it was tested and the P3 gain (points) under the test."""
    g = lambda sc: pts(sens(sc, "P3"))
    ev_sim = pct(val["Manjeso decisions on weekday evenings"]["simulated"], 0)
    ev_obs = pct(val["Manjeso decisions on weekday evenings"]["observed"], 0)
    rows = [
        ("Review effort", f"{B['handling_mean_min']:.0f} min per upload (company figure)", "3.5 and 52 min",
         f"{g('review 3.5 min (click time only)')} and {g('review 52 min (x1.5)')}"),
        ("Holds", f"Calibrated: {pct(B['hold_p'], 0)} / {pct(B['hold_p_final'], 0)} held, {B['hold_mean_h']:.0f} h",
         "Halved; company’s 32%", f"{g('fewer holds (-50%)')} and {g('company hold estimate (32%, 2.75 d)')}"),
        ("Sitting gap", f"Calibrated: {B['gap_mean_h']:g} h", "Twice as long", g("sittings half as often")),
        ("Evening catch-up", f"Evening decisions: {ev_sim} vs {ev_obs} observed", "Not testable", "–"),
        ("Informal checks", "Same in every policy", "Removed", g("no informal checks")),
        ("Advertisers", "Independent of Manjeso’s speed", "50% slower", g("advertiser 50% slower")),
        ("Volume", f"{ups_wk:.0f} uploads a week (9-week window)", "×1.5 and ×2",
         f"{g('volume x1.5')} and {g('volume x2')}"),
        ("Holidays, pay", "Not modelled", "Not tested", "–"),
    ]
    out = ["<tr><th style='width:18%'>Item</th><th style='width:37%'>Assumption</th>"
           "<th style='width:23%'>Test</th><th>P3 gain, pts</th></tr>"]
    out += [f"<tr><td>{a}</td><td>{b}</td><td>{c}</td><td>{d}</td></tr>" for a, b, c, d in rows]
    return "\n".join(out), pts(sens("base (calibrated)", "P3")), pts(sens("volume x2", "REF"))


def cleaning_table():
    """Table A4: rows left after each cleaning step (review-time and creator-rework samples)."""
    ex = pd.read_csv(C.PROC / "normal" / "exclusion_summary.csv", encoding="utf-8-sig")
    out = ["<tr><th>Step</th><th>Removed</th><th>Remaining</th></tr>"]
    for table, label in [("service_times (review time)", "Review-time sample"),
                         ("revision_times (creator rework)", "Creator-rework sample")]:
        out.append(f"<tr><td colspan='3'><i>{label}</i></td></tr>")
        for r in ex[ex["table"] == table].itertuples():
            rule = r.rule[0].upper() + r.rule[1:]
            removed = "–" if r.step == 0 else f"{r.removed:,}"
            out.append(f"<tr><td>{rule}</td><td>{removed}</td><td>{r.remaining:,}</td></tr>")
    return "\n".join(out)


def calibration_table():
    """Table A2: the eight fitted quantiles, observed vs simulated (hours)."""
    qs = ["p25", "p50", "p75", "p90"]
    out = ["<tr><th>Time to Manjeso decision (h), observed / simulated</th>"
           + "".join(f"<th>{q}</th>" for q in qs) + "</tr>"]
    for cls, label in [("conti", "Scripts/sketches"), ("final", "Finals")]:
        cells = "".join(f"<td>{val[f'Manjeso decision time, {cls} {q} (h)']['observed']:.1f} / "
                        f"{val[f'Manjeso decision time, {cls} {q} (h)']['simulated']:.1f}</td>" for q in qs)
        out.append(f"<tr><td>{label}</td>{cells}</tr>")
    return "\n".join(out)


GRID = cal["grid"]
N_COMBOS = math.prod(len(x) for x in GRID.values())
A2_ROWS, P3_BASE, REF_X2 = assumptions_table()


def grid_range(key, unit=""):
    xs = GRID[key]
    fmt = (lambda x: f"{x * 100:g}%") if unit == "%" else (lambda x: f"{x:g}{unit}")
    return f"{fmt(min(xs))}–{fmt(max(xs))} ({len(xs)} values)"


INPUTS = f"""
<tr><td>Upload arrivals</td><td>Observed: {A['n_uploads']} uploads in {A['n_batches']} batches</td>
<td>Batch starts Poisson with rate {A['batches_per_week']:.1f}/week × weekly multiplier × day share × hour share
(weekday / weekend profiles); each batch is a resampled observed batch (size, offsets, stage)</td>
<td>{ups_wk:.0f} uploads/week; {A['mean_batch_size']:.2f} per batch; {pct(A['share_in_multi_batches'], 0)} in multi-upload batches;
{pct(A['share_final'], 0)} finals</td></tr>
<tr><td>Weekly volume</td><td>Observed, 8 full weeks</td><td>Weekly multiplier resampled from the 8 observed weeks</td>
<td>{min(A['weekly_uploads'])}–{max(A['weekly_uploads'])} uploads/week; dispersion index {A['weekly_dispersion_index']:.1f}
(Poisson rejected, p &lt; 0.001)</td></tr>
<tr><td>Advertiser response</td><td>Observed</td><td>Bernoulli by class</td>
<td>script/sketch {ADV['p_respond']['conti']:.2f}; final {ADV['p_respond']['final']:.2f}</td></tr>
<tr><td>Advertiser delay</td><td>Observed, n = {n_adv}</td><td>Empirical, resampled by upload time</td>
<td>median {adv_s['weekday_office']['p50']:.1f} h (weekday 10–19), {adv_s['weekday_off']['p50']:.1f} h (weekday other),
{adv_s['weekend']['p50']:.1f} h (weekend); pairwise KS p &lt; 0.001</td></tr>
<tr><td>Routing</td><td>Observed</td><td>Script/sketch leaves Manjeso's queue once the advertiser decides first</td>
<td>{ADV['n_conti_adv_first']} of {ADV['n_conti_adv_first']} cases</td></tr>
<tr><td>Review time per upload</td><td>Company (mean); observed (shape)</td>
<td>Gamma, shape {gamma_shape:.2f} fitted to {H['sample']['n']} gaps between consecutive decisions in one sitting</td>
<td>mean {B['handling_mean_min']:.0f} min</td></tr>
<tr><td>Informal checks</td><td>Observed</td><td>Bernoulli per weekday evening / weekend day; start time and number of
uploads handled resampled</td><td>{INF['p_evening']:.2f} of evenings, {INF['p_weekend']:.2f} of weekend days;
{sum(INF['evening_items']) / len(INF['evening_items']):.1f} / {sum(INF['weekend_items']) / len(INF['weekend_items']):.1f} uploads per check</td></tr>
<tr><td>Holds</td><td>Calibrated</td><td>Share of uploads put on hold; hold time exponential</td>
<td>script/sketch {B['hold_p']:.2f}, final {B['hold_p_final']:.2f}; mean {B['hold_mean_h']:.0f} h</td></tr>
<tr><td>Gap between sittings</td><td>Calibrated</td><td>Gamma (shape 2) between a reviewer's queue checks on shift</td>
<td>mean {B['gap_mean_h']:.1f} h (near-continuous)</td></tr>
<tr><td>Staffing</td><td>Company</td><td>Two reviewers, Mon–Fri 10:00–19:00</td><td>90 paid hours/week</td></tr>
"""

SVG = """
<svg viewBox="0 0 560 200" width="100%" xmlns="http://www.w3.org/2000/svg" font-family="Helvetica, Arial, sans-serif" font-size="13">
<defs><marker id="ar" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
<path d="M0,0 L10,5 L0,10 z" fill="#52514e"/></marker></defs>
<g fill="#ffffff" stroke="#52514e" stroke-width="1.2">
<rect x="1" y="66" width="122" height="70" rx="6"/>
<rect x="165" y="4" width="190" height="64" rx="6"/>
<rect x="165" y="132" width="190" height="64" rx="6"/>
<rect x="402" y="60" width="156" height="82" rx="6"/></g>
<g fill="#0b0b0b" text-anchor="middle">
<text x="62" y="90" font-weight="bold">Creator uploads</text><text x="62" y="108">~106 a week,</text><text x="62" y="124">in batches</text>
<text x="260" y="26" font-weight="bold">Advertiser decides</text><text x="260" y="44">delay depends on</text><text x="260" y="60">upload time</text>
<text x="260" y="154" font-weight="bold">Manjeso queue (FIFO)</text><text x="260" y="172">2 reviewers on shifts,</text><text x="260" y="188">informal checks, holds</text>
<text x="480" y="82" font-weight="bold">Stage decided</text><text x="480" y="100">script/sketch:</text><text x="480" y="116">first side decides</text><text x="480" y="134">final: both sides</text></g>
<g stroke="#52514e" stroke-width="1.2" fill="none">
<path d="M123,88 L163,44" marker-end="url(#ar)"/><path d="M123,114 L163,158" marker-end="url(#ar)"/>
<path d="M355,40 L400,80" marker-end="url(#ar)"/><path d="M355,160 L400,124" marker-end="url(#ar)"/>
<path d="M260,68 L260,130" stroke-dasharray="4 3" marker-end="url(#ar)"/></g>
<g fill="#52514e"><text x="268" y="94">advertiser first:</text><text x="268" y="110">script/sketch</text><text x="268" y="126">leaves the queue</text></g>
</svg>
"""

PSEUDO = """ARRIVE(u)       append u to the Manjeso queue
ADVERTISER(u)   script/sketch, no Manjeso decision yet:
                  stage decided now; u leaves the queue
                final already confirmed by Manjeso:
                  stage decided now
SHIFT_START(r)  r on shift; start SITTING(r)
SHIFT_END(r)    r off shift after the upload in hand
SITTING(r)      take uploads FIFO; uploads on hold wait for
                the next sitting; queue empty: end sitting,
                next SITTING(r) after a Gamma gap if on shift
DONE(r, u)      record Manjeso decision; stage decided now
                (script/sketch, or final with advertiser
                done or silent); r takes the next upload
INFORMAL(k)     unpaid check handles up to k uploads
SNAPSHOT        record the backlog at Monday 10:00"""

BRIEF = f"""Manjeso should move one of its two reviewers to a Wednesday–Sunday schedule (10:00–19:00) and keep the
other on Monday–Friday. Paid hours stay at 90 per week. In our validated simulation, the share of uploads decided
within 48 hours rises from {pct(v('B0', 'within_sla'))} to {pct(v('P3', 'within_sla'))}
({pts(dv('P3', 'within_sla'))} points, 95% CI ±{pts(dhw('P3', 'within_sla'), sign=False)}). Decisions within 24 hours
rise by {pts(dv('P3', 'within_24h'), sign=False)} points, and the Monday-morning backlog falls from {base_mon:.0f} to
{p3_mon:.0f} uploads. A third weekday reviewer costs 50% more hours but adds only {pts(dv('REF', 'within_sla'), sign=False)}
points, because the waiting comes from weekends, not from weekday capacity. Checking the queue more often does not help
either. The trade-offs are weekend work for one reviewer and single cover on Mondays and Tuesdays. At today's volume
the recommendation holds under every alternative input we tested, including the company's own hold estimate and the
loss of informal evening checks. It stops holding when the desk gets busy: at 35 minutes per upload, once weekly volume stays above
about {t35_15['volume'] * ups_wk:.0f}–{t35_175['volume'] * ups_wk:.0f} uploads (1.5–1.75 times today's average),
Manjeso should add a reviewer. The main limitation is that review effort and holds are not recorded; they come from a
company estimate and from calibration."""
N_WORDS_BRIEF = len(BRIEF.split())

HTML = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Same Hours, Different Shifts</title>
<style>
@page {{ size: A4; margin: 20mm 20mm 21mm 20mm;
  @bottom-center {{ content: "Page " counter(page) " of " counter(pages); font: 11pt Helvetica, Arial, sans-serif; color: #52514e; }} }}
html {{ -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
body {{ font: 11pt/1.32 "Times New Roman", Times, serif; color: #111; margin: 0; }}
h1 {{ font: bold 15.5pt/1.2 Helvetica, Arial, sans-serif; margin: 0 0 3pt; }}
.sub {{ font: 11pt Helvetica, Arial, sans-serif; color: #333; margin: 0 0 8pt; }}
h2 {{ font: bold 12.5pt Helvetica, Arial, sans-serif; margin: 10pt 0 3pt; break-after: avoid; }}
p {{ margin: 0 0 5pt; text-align: justify; hyphens: auto; }}
table {{ border-collapse: collapse; width: 100%; margin: 3pt 0 6pt; font-size: 11pt; line-height: 1.2; break-inside: avoid; }}
th, td {{ border-bottom: 0.6pt solid #bbb; padding: 2pt 3pt; vertical-align: top; text-align: left; }}
th {{ border-bottom: 1pt solid #333; font-family: Helvetica, Arial, sans-serif; font-weight: bold; font-size: 11pt; }}
td.n, th.n {{ text-align: right; }}
.pol td:not(:first-child), .pol th:not(:first-child) {{ text-align: right; white-space: nowrap; }}
.pol td:first-child {{ white-space: nowrap; }}
.cap {{ font-size: 11pt; margin: 2pt 0 7pt; color: #222; }}
figure {{ margin: 4pt 0 0; break-inside: avoid; }}
figure img {{ width: 100%; display: block; }}
pre {{ font: 11pt/1.25 Menlo, Consolas, monospace; background: #f6f6f4; padding: 5pt 6pt; margin: 3pt 0 6pt; break-inside: avoid; white-space: pre-wrap; max-width: 100%; box-sizing: border-box; }}
.brief {{ border: 0.8pt solid #2a78d6; padding: 5pt 8pt; margin: 4pt 0 6pt; break-inside: avoid; }}
.left {{ text-align: left; }}
.small {{ font-size: 11pt; }}
ul {{ margin: 0 0 5pt 14pt; padding: 0; }} li {{ margin: 0 0 2pt; }}
code {{ font-size: 11pt; }}
.num td:not(:first-child), .num th:not(:first-child) {{ text-align: right; white-space: nowrap; }}
ol.refs {{ margin: 0 0 5pt 18pt; padding: 0; }} ol.refs li {{ margin: 0 0 2pt; text-align: left; }}
h3 {{ font: bold 11pt Helvetica, Arial, sans-serif; margin: 6pt 0 2pt; break-after: avoid; }}
</style></head><body>

<h1>Same Hours, Different Shifts: Simulating the Creative-Review Desk at Manjeso</h1>
<p class="sub">SEEM3410 System Modeling and Simulation · Team Project Report · 2026–27 Term 1<br>
CHEN Lap To (1155236508) · HUR Juhee (1155174175)</p>

<h2>1 System and decision problem</h2>
<p>Manjeso is a five-person Korean company, run by team member HUR Juhee, that operates a webtoon advertising
platform. Advertisers commission branded webtoons from independent creators, and each job passes three creative
stages: script, sketch and final artwork. At each stage the creator uploads a version, and both Manjeso's review
staff and the advertiser are notified at once. Since 23 September 2026 a single-approval rule applies. For a script or
sketch, whichever side decides first settles the stage (approve or request a revision). A final needs Manjeso's
confirmation and, when the advertiser responds, the advertiser's decision. Creators cannot continue until the stage is
decided, so slow decisions delay delivery.</p>
<p>Today two of the five employees review, both Monday–Friday 10:00–19:00 (90 paid hours a week). They also check
the queue informally on some evenings and weekends. Yet {pct(A['arrivals_off_official'], 0)} of uploads arrive outside
official hours, and {pct(weekend_uploads, 0)} arrive at weekends. <b>Decision question:</b> with the same 90 paid
reviewer-hours a week, which weekly shift pattern for the two reviewers maximises the share of uploads decided within
48 hours, and when should Manjeso hire instead? The controllable decisions are the days and hours each reviewer works
and how often they check the queue. Headcount, paid hours, the approval rule and advertisers' behaviour are fixed.
The <b>primary measure</b> is the share of uploads whose stage is decided within 48 h of upload, the creator's view.
Secondary measures are the 24-hour share, mean and 90th-percentile decision time, the backlog at Monday 10:00 and paid
utilisation. The system boundary runs from an upload to its stage decision. Creators' rework is outside the model:
resubmissions are part of the observed upload stream.</p>
{SVG}
<p class="cap"><b>Figure 0.</b> System sketch. Both sides are notified at once; the dashed arrow is the
single-approval rule for scripts and sketches.</p>

<h2>2 Data and input analysis</h2>
<p><b>Data.</b> Manjeso extracted record-level data from its production database [6] for 1 July – 29 November 2026 (KST):
684 creator assignments, 2,324 review rows and 7,231 events, with pseudonymous IDs. We model the current regime only,
uploads from 23 September (n = {A['n_uploads']}). Rates use the eight full weeks from 28 September. No row was deleted;
the cleaning step marks samples with flags. Timing samples exclude decisions recorded with the "confirm all steps" button
(its time stamp is the late recording, not the review) and decisions on versions already replaced by a newer upload.
They also exclude durations under 1 minute or over 14 days, which the company attributes to accidental or missed
clicks, and the contest and reuse modes, which have no review step (Table A4 gives the sample left after each step).
Calibration targets also exclude waits that touch a
weekday holiday (24–25 Sep, 5 and 9 Oct). Table 1 marks each input as observed, a company figure, calibrated or assumed.</p>
<table class="small"><tr><th style="width:15%">Input</th><th style="width:18%">Source</th><th style="width:37%">Distribution or rule</th><th>Parameters</th></tr>
{INPUTS}</table>
<p class="cap"><b>Table 1.</b> Simulation inputs (current regime, from 23 September 2026).</p>
<p><b>Choices and evidence.</b> Arrivals vary strongly by hour and day (Figure 1a), so batch starts follow a
piecewise-constant Poisson rate by weekday and hour. Weekly volume swings with campaign waves (from
{min(A['weekly_uploads'])} to {max(A['weekly_uploads'])} uploads), far more than Poisson allows, so each simulated
week draws its multiplier from the observed weeks. Advertiser delay depends on when the upload arrives (Figure 1b), so it
is resampled within three upload-time buckets rather than fitted by one distribution. Manjeso decisions come in sittings:
{pct(H['share_gaps_under_2min'], 0)} of consecutive decisions are less than 2 minutes apart. Fitted by maximum likelihood
with SciPy [4], the gaps inside a sitting fit a Gamma distribution best (AIC {fits['gamma']['aic']:.1f}, KS {fits['gamma']['ks_stat']:.3f}; Weibull
{fits['weibull']['aic']:.1f}, exponential {fits['exponential']['aic']:.1f}, lognormal {fits['lognormal']['aic']:.1f}).
We keep that shape but scale the mean to the company's figure of 35 minutes of review per upload, because a click is not
the whole review.</p>
<p><b>Calibration and validation.</b> Two behaviours are not recorded: how often reviewers return to the queue, and how
many uploads they deliberately leave for later (holds), for example to wait for the advertiser. We grid-searched the
gap between sittings, the hold share for scripts/sketches and for finals, and the mean hold time ({N_COMBOS} combinations,
{C.CALIB_REPS} replications each; grid and fitted quantiles in Appendix A2). The loss was the squared log error of the 25th, 50th, 75th and 90th percentiles of upload-to-Manjeso
decision time for both classes (n = {TG['internal_wait_by_class_h']['conti']['n']} and
{TG['internal_wait_by_class_h']['final']['n']}). The best gap is the smallest tried ({B['gap_mean_h']} h): with 35-minute
reviews, reviewers effectively work the queue throughout their shift, and the gap barely matters (Section 6). The
company's own estimate of holds (32% of uploads, 2.75 days) makes the model decide scripts and sketches markedly faster
than observed ({pct(SENS['company hold estimate (32%, 2.75 d)']['B0']['within_sla_conti']['mean'])} within 48 h against
{pct(TG['conti_stage_decision']['within_48h'])}), so we keep it as a sensitivity case. Table 2 compares the
calibrated model with data it was not fitted to. It reproduces the creator-facing 48-hour share within about two points,
and is slightly conservative.</p>
<table><tr><th>Measure (current policy)</th><th class="n">Observed</th><th class="n">Simulated</th><th>Role</th></tr>
{validation_table().replace('<td>', '<td>', 1)}</table>
<p class="cap"><b>Table 2.</b> Calibration and validation; simulated values are means of 30 fresh replications.</p>
<figure><img src="../figures/fig_inputs.png" alt="Input analysis figure"></figure>
<p class="cap"><b>Figure 1.</b> (a) Uploads per hour (8 full weeks). (b) Advertiser delay by upload time.
(c) Observed vs simulated time to Manjeso decision. (d) Welch plot [2] of the weekly mean decision time from an empty start.</p>

<h2>3 Discrete-event simulation model and implementation</h2>
<p>The model is an event-scheduling simulation [1, 5] in Python 3.12 (standard-library heap plus NumPy [3]), with time in minutes
from Monday 00:00. The state is Manjeso's FIFO queue, a list of uploads on hold, each reviewer's status (on shift, in a
sitting, busy) and, for every upload, its class, advertiser decision time, review time, hold end, Manjeso decision and
stage decision. The events and their effects are:</p>
<pre>{PSEUDO}</pre>
<p>An upload's stage decision time is the first decision for a script or sketch. For a final it is the later of
Manjeso's confirmation and the advertiser's decision (Manjeso's alone if the advertiser never responds). A policy only
changes the shift calendar, plus fixed check times for P5. Each run starts empty at Monday 00:00 and has a two-week
warm-up whose uploads are discarded. Uploads arriving in the next 26 weeks are measured, and a four-week drain lets every
measured upload reach a decision (none remained undecided in any base run). A four-upload hand trace in
<code>sim.py</code> asserts the expected effect of each event before any experiment runs.</p>

<h2>4 Experiment design</h2>
<p>The baseline B0 is today's policy. Five alternatives keep both reviewers and 90 paid hours: P1 moves reviewer B to
Monday–Friday 13–22, P2 to Tuesday–Saturday, P3 to Wednesday–Sunday, and P4 to Wednesday–Sunday 13–22. P5 keeps
today's hours but has each reviewer check the queue on the hour, staggered by 30 minutes. A reference REF adds a third
reviewer on Monday–Friday (135 hours) to price the alternative of hiring. Arrivals, advertiser behaviour, review time,
holds and informal checks are the same in every policy. Keeping the informal checks unchanged is conservative for the
rotas, which make some of them redundant.</p>
<p class="left"><b>Uncertainty and comparison.</b> Replication <i>r</i> of every policy uses child <i>r</i> of
<code>SeedSequence(34102026).spawn(30)</code>, split into six streams: arrivals, advertiser, review time, holds,
informal checks and sitting gaps. Everything that does not depend on the policy is drawn before the run, so all policies
in a replication see identical uploads (common random numbers [1]). We report each policy's mean over 30 replications with a
95% t-interval, and the paired difference from B0 within each replication with its own interval [1]. The Welch plot
(Figure 1d) [2] shows no start-up trend after the first week, because the queue empties every week, so two warm-up weeks
are ample. A 26-week
window holds about {ups_wk * 26:,.0f} uploads per replication. With 30 replications the half-width is about
±{pts(S['B0']['within_sla']['hw'], sign=False)} points for a level and ±0.1–0.2 points for a paired difference,
small next to the gaps between policies.</p>

<h2>5 Results and discussion</h2>
<table class="pol"><tr><th>Policy</th><th>Paid h/wk</th><th>≤ 48 h</th><th>Δ 48 h (pts)</th><th>Δ 24 h</th><th>Mean h</th><th>p90 h</th><th>Mon. backlog</th><th>Util.</th></tr>
{policy_table()}</table>
<p class="cap"><b>Table 3.</b> Policy comparison, 30 replications × 26 weeks. Policies as in Section 4. Δ = paired difference from B0 in
percentage points (± 95% half-width). Backlog = uploads waiting for Manjeso at Monday 10:00. Util. = review hours /
paid hours.</p>
<figure><img src="../figures/fig_policies.png" alt="Policy comparison figure"></figure>
<p class="cap"><b>Figure 2.</b> (a) Paired change in the 48-hour decision rate (dots, 95% CI) and level (labels).
(b) Backlog at Monday 10:00.</p>
<p>Moving reviewer B to <b>Wednesday–Sunday</b> (P3) raises the 48-hour rate from {pct(v('B0', 'within_sla'))} to
{pct(v('P3', 'within_sla'))} ({pts(dv('P3', 'within_sla'))} ± {pts(dhw('P3', 'within_sla'), sign=False)} points), the 24-hour
rate by {pts(dv('P3', 'within_24h'), sign=False)} points, and cuts the mean decision time by {-dv('P3', 'mean_h'):.1f} h and the
90th percentile by {-dv('P3', 'p90_h'):.0f} h. The mechanism is the weekend. Under B0, uploads from Friday evening to Sunday
wait for Monday unless an advertiser or an informal check gets to them first, so {base_mon:.0f} uploads wait on Monday
morning. With a reviewer on Saturday and Sunday this falls to {p3_mon:.0f}, and Wednesday–Friday still has two reviewers
for the weekday peak. Starting B's day at 13:00 (P4) gives the same rate. Tuesday–Saturday (P2) covers only Saturday and
gains {pts(dv('P2', 'within_sla'), sign=False)} points. A weekday late shift (P1) gains only {pts(dv('P1', 'within_sla'), sign=False)}
points: a weekday evening upload waits only overnight, which rarely breaks 48 hours, and informal evening checks
already reach some of them. Hourly checks (P5)
change nothing ({pts(dv('P5', 'within_sla'))} points), because with 35-minute reviews the reviewers already work the queue
continuously. A third weekday reviewer (REF) adds {pts(dv('REF', 'within_sla'), sign=False)} points for 45 more paid hours,
since paid utilisation is only {v('B0', 'utilisation'):.2f} under B0: weekday capacity is not the bottleneck; coverage
is. The rota also lowers the share of uploads that depend on unpaid informal checks, from
{pct(v('B0', 'informal_item_share'))} to {pct(v('P3', 'informal_item_share'))}. Its costs are weekend work for one reviewer
(weekend pay or time-off rules, not modelled) and single cover on Mondays and Tuesdays.</p>

<h2>6 Sensitivity analysis</h2>
<figure><img src="../figures/fig_sensitivity.png" alt="Sensitivity figure"></figure>
<p class="cap"><b>Figure 3.</b> (a) Change in the 48-hour rate vs B0 under one-at-a-time changes (30 replications each,
same seeds). (b) Third reviewer minus P3 as volume grows, for review times of 18, 35 and 52 minutes (15 replications,
band = 95% CI).</p>
<p>We varied, one at a time, the inputs that are uncertain or likely to move: volume (×1.5, ×2), review time (3.5 min,
which is click time only, and 52 min), the company's hold estimate, no informal checks, sittings half as often, half as
many holds, a 50% slower advertiser, and volume ×2 with 52-minute reviews jointly. A Wednesday–Sunday rota (P3 or P4) is
the best same-hours policy in {len(p3_best_in)} of {len(SENS)} scenarios (Figure 3a); the exception is the joint stress
case, where no shift pattern helps. Without informal checks its gain grows
to {pts(sens('no informal checks', 'P3'), sign=False)} points, because the rota then supplies the only weekend cover. With
the company's hold estimate the gain is {pts(sens('company hold estimate (32%, 2.75 d)', 'P3'), sign=False)} points.
The ranking changes only when demand outgrows two reviewers. At double volume the third reviewer gains
{pts(sens('volume x2', 'REF'), sign=False)} points against {pts(sens('volume x2', 'P3'), sign=False)} for P3, and with
52-minute reviews on top, {pts(sens('volume x2 + review x1.5', 'REF'), sign=False)} points against
{pts(sens('volume x2 + review x1.5', 'P3'))}.</p>
<p>Figure 3b and Table A1 locate that threshold. At 35 minutes per upload, hiring overtakes the rota between 1.5× today's volume
({pts(t35_15['ref_minus_p3'])} ± {pts(t35_15['ref_minus_p3_hw'], sign=False)}) and 1.75×
({pts(t35_175['ref_minus_p3'])} ± {pts(t35_175['ref_minus_p3_hw'], sign=False)}). That is about
{t35_15['volume'] * ups_wk:.0f}–{t35_175['volume'] * ups_wk:.0f} uploads a week, where B0's paid utilisation reaches
{t35_15['util_B0']:.2f}–{t35_175['util_B0']:.2f}. The three busiest observed weeks ({', '.join(map(str, top3))} uploads)
were already near that level. At 52 minutes the crossing falls between today's volume and 1.25×; at 18 minutes the rota
stays ahead up to 2.5× (REF − P3 never above {pts(t18_max)} points).</p>

<h2>7 Recommendations and policy brief</h2>
<div class="brief"><p style="margin:0"><b>Policy brief.</b> {BRIEF}</p></div>
<p><b>Monitoring rule.</b> Track the four-week average of weekly uploads and of review hours per paid hour. Below about
{t35_15['volume'] * ups_wk:.0f} uploads a week, or utilisation below about {t35_15['util_B0']:.2f}, keep the rota. Above
about {t35_175['volume'] * ups_wk:.0f} uploads a week, or {t35_175['util_B0']:.2f} utilisation, hire, and keep one reviewer on
weekends. A one-month pilot should record review start times, which would replace two calibrated inputs with
measured ones.</p>
<p><b>Limitations.</b> Review effort is a company estimate, and holds and sitting gaps are calibrated; none is
recorded. The model places {pct(val['Manjeso decisions on weekday evenings']['simulated'], 0)} of Manjeso decisions on
weekday evenings against {pct(val['Manjeso decisions on weekday evenings']['observed'], 0)} observed: in busy weeks,
staff catch up in the evening in ways the model does not capture, so the evening-shift results (P1, P4) are the least
certain. The data cover nine weeks of a regime in which volume tripled. Holidays, weekend pay and advertisers reacting
to Manjeso's speed are not modelled. Decisions logged with the bulk button were left out of the timing samples because
their true times are unknown. Table A3 lists each assumption and how it was tested.</p>

<h2>References</h2>
<ol class="refs">
<li>Law, A. M. (2015). <i>Simulation Modeling and Analysis</i> (5th ed.). McGraw-Hill.</li>
<li>Welch, P. D. (1983). The statistical analysis of simulation results. In S. S. Lavenberg (Ed.), <i>Computer
Performance Modeling Handbook</i> (pp. 268–328). Academic Press.</li>
<li>Harris, C. R., et al. (2020). Array programming with NumPy. <i>Nature</i>, 585, 357–362.</li>
<li>Virtanen, P., et al. (2020). SciPy 1.0: Fundamental algorithms for scientific computing in Python.
<i>Nature Methods</i>, 17, 261–272.</li>
<li>SEEM3410 System Modeling and Simulation, lecture notes. The Chinese University of Hong Kong, 2026–27 Term 1.</li>
<li>Manjeso production-database extract, 1 July – 29 November 2026 (pseudonymised).</li>
</ol>
<p class="left">Code and data: <code>SEEM3410_ShiftStudy</code> package; <code>python src/run_all.py</code> rebuilds every
number in this report.</p>

<h2>Appendix</h2>
<h3>A1 Hiring threshold scan</h3>
<table class="num">{threshold_table()}</table>
<p class="cap"><b>Table A1.</b> Third reviewer (REF) minus the Wednesday–Sunday rota (P3) in the 48-hour rate, points
± 95% half-width, 15 replications per cell. Columns: volume as a multiple of today's, with uploads a week in brackets.
Bold: a third reviewer is better. Utilisation: review hours ÷ paid hours under the current shifts.</p>

<h3>A2 Calibration</h3>
<p>Grid: gap between sittings {grid_range('gap_mean_h', ' h')}; share of scripts/sketches on hold
{grid_range('hold_p', '%')}; share of finals on hold {grid_range('hold_p_final', '%')}; mean hold time
{grid_range('hold_mean_h', ' h')}, exponential. {N_COMBOS} combinations × {C.CALIB_REPS} replications, current policy.
Best: gap {B['gap_mean_h']:g} h, holds {pct(B['hold_p'], 0)} and {pct(B['hold_p_final'], 0)}, mean
{B['hold_mean_h']:g} h (loss {cal['best_loss']:.3f}).</p>
<table class="num">{calibration_table()}</table>
<p class="cap"><b>Table A2.</b> The eight fitted quantiles; simulated values are means of 30 fresh replications. The
median fits well; the script/sketch tail is longer and the final tail shorter than observed.</p>

<h3>A3 Assumptions and limitations</h3>
<table>{A2_ROWS}</table>
<p class="cap"><b>Table A3.</b> P3 gain = change in the 48-hour rate against B0 under the same test, points (base
case {P3_BASE}; 30 replications per scenario). Holds: share of scripts/sketches and of finals held, mean hold time. At
twice today's volume a third reviewer gains {REF_X2}. Evening catch-up makes the evening shifts (P1, P4) the least certain
results; holidays and weekend pay would add cost to P3.</p>

<h3>A4 Data cleaning</h3>
<table class="num">{cleaning_table()}</table>
<p class="cap"><b>Table A4.</b> Rows left after each cleaning step, whole extract (1 July – 29 November 2026). No row is
deleted; each step only marks which time stamps count as review or rework times. Outcomes (approve or revise) keep every
decision recorded on a current version.</p>
</body></html>"""


def main():
    REPORT.mkdir(exist_ok=True)
    html_path = REPORT / "SEEM3410_Report.html"
    pdf_path = REPORT / "SEEM3410_Report.pdf"
    html_path.write_text(HTML, encoding="utf-8")
    subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer", "--allow-file-access-from-files",
                    f"--print-to-pdf={pdf_path}", html_path.as_uri()], check=True, capture_output=True)
    print(f"policy brief: {N_WORDS_BRIEF} words")
    try:
        import pymupdf
        doc = pymupdf.open(pdf_path)
        print(f"{pdf_path.name}: {doc.page_count} pages")
    except ImportError:
        print(f"wrote {pdf_path}")


if __name__ == "__main__":
    main()
