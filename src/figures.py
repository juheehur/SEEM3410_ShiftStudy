"""Report figures for A4 print (6.7 in text width). Run: python src/figures.py -> figures/*.png, *.svg"""
import json

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import config as C  # noqa: E402
import sim  # noqa: E402
from inputs import read  # noqa: E402

# Reference palette (light mode), validated: slots 1-4 adjacent CVD dE 9.1, normal-vision 22.9.
# Aqua and yellow sit below 3:1 contrast, so every series is named in a legend or a direct label.
S1, S2, S3, S4 = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
SURFACE, INK, INK2, MUTED, GRID, BAND = "#ffffff", "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#f0efec"
WIDTH = 6.7  # inches = A4 text width with 2 cm margins
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9, "axes.titlesize": 9.5, "axes.titleweight": "bold",
    "axes.labelsize": 9, "xtick.labelsize": 8.5, "ytick.labelsize": 8.5, "legend.fontsize": 8.5,
    "axes.edgecolor": MUTED, "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
    "axes.facecolor": SURFACE, "figure.facecolor": SURFACE, "axes.grid": True, "grid.color": GRID,
    "grid.linewidth": 0.6, "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 1.6,
    "legend.frameon": False, "axes.titlelocation": "left", "axes.axisbelow": True,
})
SHORT = {"B0": "B0 Current", "P1": "P1 B Mon–Fri 13–22", "P2": "P2 B Tue–Sat 10–19",
         "P3": "P3 B Wed–Sun 10–19", "P4": "P4 B Wed–Sun 13–22", "P5": "P5 Hourly checks",
         "REF": "REF +1 reviewer"}


def save(fig, name):
    C.FIGURES.mkdir(exist_ok=True)
    fig.savefig(C.FIGURES / f"{name}.png", dpi=250, bbox_inches="tight")
    fig.savefig(C.FIGURES / f"{name}.svg", bbox_inches="tight")
    plt.close(fig)


def ecdf(x):
    x = np.sort(np.asarray(x, dtype=float))
    return x, np.arange(1, len(x) + 1) / len(x)


def label_ends(ax, ends, min_gap, dx):
    """Direct labels at line ends, nudged apart vertically."""
    ends.sort(key=lambda e: e[0])
    for i in range(1, len(ends)):
        ends[i][0] = max(ends[i][0], ends[i - 1][0] + min_gap)
    for y, text, col, x in ends:
        ax.annotate(text, (x, y), xytext=(x + dx, y), textcoords="data", va="center", fontsize=8.5, color=INK,
                    bbox=dict(boxstyle="round,pad=0.15", fc=SURFACE, ec=col, lw=0.8))


def fig_inputs(inp, cal, calres):
    sub = read("submissions.csv")
    lo, hi = C.FULL_WEEKS
    a = sub[(sub["requires_review"] == 1) & (sub["submitted_at"] >= lo) & (sub["submitted_at"] < hi)]
    days = pd.date_range(lo, hi - pd.Timedelta(days=1), freq="D")
    n_wd, n_we = sum(d.dayofweek < 5 for d in days), sum(d.dayofweek >= 5 for d in days)
    we = a["submitted_at"].dt.dayofweek >= 5
    hours = np.arange(24)
    wd_rate = a.loc[~we, "submitted_at"].dt.hour.value_counts().reindex(hours, fill_value=0) / n_wd
    we_rate = a.loc[we, "submitted_at"].dt.hour.value_counts().reindex(hours, fill_value=0) / n_we

    fig, axs = plt.subplots(2, 2, figsize=(WIDTH, 4.9), gridspec_kw=dict(wspace=0.3, hspace=0.62))
    ax = axs.ravel()
    ax[0].axvspan(10, 19, color=BAND, zorder=0)
    ax[0].text(14.5, 0.03, "official hours", ha="center", fontsize=8, color=INK2)
    ax[0].plot(hours + 0.5, wd_rate.values, color=S1, label="Weekday")
    ax[0].plot(hours + 0.5, we_rate.values, color=S2, label="Weekend")
    ax[0].set(xlim=(0, 24), xticks=[0, 6, 12, 18, 24], xlabel="Hour of day (KST)", ylabel="Uploads per hour")
    ax[0].set_title("(a) When uploads arrive")
    ax[0].legend(loc="upper left")

    lab = {"weekday_office": ("Weekday 10–19", S1), "weekday_off": ("Weekday other", S2), "weekend": ("Weekend", S3)}
    for k, (name, col) in lab.items():
        x, y = ecdf(np.array(inp["advertiser"]["delays_min"][k]) / 60)
        ax[1].step(x, y, where="post", color=col, label=f"{name} ({len(x)})")
    ax[1].axvline(48, color=MUTED, lw=0.8, ls=":")
    ax[1].text(49, 0.94, "48 h", color=INK2, fontsize=8)
    ax[1].set(xlim=(0, 120), ylim=(0, 1.0), xlabel="Hours from upload", ylabel="Share decided (n uploads)")
    ax[1].set_title("(b) Advertiser delay by upload time")
    ax[1].legend(loc="lower right", fontsize=8, handlelength=1.4, borderaxespad=0.2)

    svc = read("service_times.csv")
    s = svc[(svc["use_for_service_time_normal"] == 1) & (svc["reviewer_type"] == "internal")
            & (svc["review_requested_at"] >= C.REGIME_START) & (svc["stage"] != "final")]
    obs = s["review_elapsed_hours"].to_numpy()
    simw = []
    for seed in range(5):
        ups, st, win = sim.simulate(inp, C.POLICIES["B0"], sim.Params(**cal), 900 + seed, 2, 12, 4)
        simw += [(u.internal_t - u.t) / 60 for u in ups
                 if win[0] <= u.t < win[1] and not u.final and u.internal_t < sim.INF and 1 <= u.internal_t - u.t <= 14 * 1440]
    for data, col, name in [(obs, S1, f"Observed (n={len(obs)})"), (simw, S2, "Simulated, current policy")]:
        x, y = ecdf(data)
        ax[2].step(x, y, where="post", color=col, label=name)
    ax[2].set(xlim=(0, 150), ylim=(0, 1.0), xlabel="Hours from upload to Manjeso decision", ylabel="Cumulative share")
    ax[2].set_title("(c) Calibration, script/sketch uploads")
    ax[2].legend(loc="lower right", fontsize=8)

    w = np.array(calres["welch_weekly_mean_h"])
    ma = pd.Series(w).rolling(3, center=True, min_periods=1).mean()
    ax[3].plot(np.arange(1, len(w) + 1), w, color=S1, lw=1.0, marker="o", ms=3, label="Weekly mean (10 reps)")
    ax[3].plot(np.arange(1, len(w) + 1), ma, color=S2, label="3-week moving average")
    ax[3].axvspan(0.5, C.WARMUP_WEEKS + 0.5, color=BAND, zorder=0)
    ax[3].text(C.WARMUP_WEEKS / 2 + 0.5, w.min() - 2.4, "warm-up", ha="center", fontsize=8, color=INK2)
    ax[3].set(xlim=(0.5, len(w) + 0.5), ylim=(w.min() - 3, w.max() + 5), xlabel="Week of simulation (empty start)",
              ylabel="Mean decision time (h)")
    ax[3].set_title("(d) Welch check of the warm-up")
    ax[3].legend(loc="upper right", fontsize=8, ncol=1)
    save(fig, "fig_inputs")


def fig_policies(res):
    s = res["summary"]
    order = sorted([p for p in s if p != "B0"], key=lambda p: s[p]["within_sla"]["diff"])
    fig, ax = plt.subplots(1, 2, figsize=(WIDTH, 2.7), gridspec_kw=dict(wspace=0.62, width_ratios=[1.25, 1]))
    y = np.arange(len(order))
    d = np.array([s[p]["within_sla"]["diff"] for p in order]) * 100
    hw = np.array([s[p]["within_sla"]["diff_hw"] for p in order]) * 100
    ax[0].axvline(0, color=MUTED, lw=0.8)
    for i, p in enumerate(order):
        face = SURFACE if p == "REF" else S1
        ax[0].errorbar(d[i], y[i], xerr=hw[i], fmt="o", ms=5.5, mfc=face, mec=S1, ecolor=S1, elinewidth=1.4, capsize=2.5)
        ax[0].annotate(f"{s[p]['within_sla']['mean'] * 100:.1f}%", (d[i] + hw[i], y[i]), xytext=(5, 0),
                       textcoords="offset points", va="center", fontsize=8.5, color=INK2)
    ax[0].set_yticks(y, [SHORT[p] for p in order])
    ax[0].set_xlabel("Change vs current, points (95% CI)")
    ax[0].set_title(f"(a) Decided within 48 h (current {s['B0']['within_sla']['mean'] * 100:.1f}%)")
    ax[0].set_xlim(min(-1, d.min() - 1), d.max() + 2.2)
    ax[0].grid(axis="y", visible=False)

    allp = ["B0"] + order
    yb = np.arange(len(allp))
    vals = [s[p]["monday_backlog"]["mean"] for p in allp]
    ax[1].barh(yb, vals, height=0.62, color=[MUTED if p == "B0" else S1 for p in allp], edgecolor=SURFACE, linewidth=2)
    for i, v in enumerate(vals):
        ax[1].text(v + 0.4, yb[i], f"{v:.1f}", va="center", fontsize=8.5, color=INK2)
    ax[1].set_yticks(yb, [SHORT[p] for p in allp])
    ax[1].set_xlim(0, max(vals) * 1.18)
    ax[1].set_xlabel("Uploads waiting, Monday 10:00")
    ax[1].set_title("(b) Weekend backlog")
    ax[1].grid(axis="y", visible=False)
    save(fig, "fig_policies")


def fig_sensitivity(res):
    sens = res["sensitivity"]
    scen = list(sens)
    pols = [("P3", S1), ("P2", S2), ("P1", S3), ("REF", S4)]
    fig, ax = plt.subplots(1, 2, figsize=(WIDTH, 3.4), gridspec_kw=dict(wspace=0.32, width_ratios=[1.25, 1]))
    y = np.arange(len(scen))[::-1]
    ax[0].axvline(0, color=MUTED, lw=0.8)
    for j, (p, col) in enumerate(pols):
        off = (j - 1.5) * 0.17
        ax[0].scatter([sens[sc][p]["within_sla"]["diff"] * 100 for sc in scen], y + off, s=20, color=col,
                      edgecolor=SURFACE, linewidth=0.8, label=SHORT[p], zorder=3)
    ax[0].set_yticks(y, scen)
    ax[0].set_xlabel("Change in 48 h rate vs current (points)")
    ax[0].set_title("(a) One-at-a-time sensitivity")
    ax[0].legend(loc="upper center", bbox_to_anchor=(0.3, -0.2), ncol=2, scatterpoints=1, columnspacing=1.0)
    ax[0].grid(axis="y", visible=False)

    thr = pd.DataFrame(res["thresholds"])
    ax[1].axhline(0, color=MUTED, lw=0.8)
    ends = []
    for eff, col in [(0.5, S3), (1.0, S1), (1.5, S2)]:
        t = thr[thr["effort"] == eff]
        ax[1].fill_between(t["volume"], (t["ref_minus_p3"] - t["ref_minus_p3_hw"]) * 100,
                           (t["ref_minus_p3"] + t["ref_minus_p3_hw"]) * 100, color=col, alpha=0.15, lw=0)
        ax[1].plot(t["volume"], t["ref_minus_p3"] * 100, color=col, marker="o", ms=3.5)
        ends.append([float(t["ref_minus_p3"].iloc[-1] * 100), f"{eff * C.REVIEW_MIN:.0f} min", col,
                     float(t["volume"].iloc[-1])])
    label_ends(ax[1], ends, 3.0, 0.06)
    lo_y = min(-8.0, float((thr["ref_minus_p3"] - thr["ref_minus_p3_hw"]).min() * 100) - 3)
    ax[1].set_ylim(bottom=lo_y)
    ax[1].set_xlim(thr["volume"].min() - 0.1, thr["volume"].max() + 0.55)
    ax[1].set(xlabel="Upload volume (× today's)", ylabel="REF minus P3 (points)")
    ax[1].set_title("(b) When a third reviewer wins")
    ax[1].text(thr["volume"].min() - 0.05, ax[1].get_ylim()[1] * 0.88, "above 0: hire", fontsize=8.5, color=INK2)
    ax[1].text(thr["volume"].min() - 0.05, lo_y + 1.0, "below 0: Wed–Sun rota", fontsize=8.5, color=INK2)
    save(fig, "fig_sensitivity")


if __name__ == "__main__":
    inp = json.loads((C.RESULTS / "inputs.json").read_text())
    calres = json.loads((C.RESULTS / "calibration.json").read_text())
    res = json.loads((C.RESULTS / "results.json").read_text())
    fig_inputs(inp, calres["best"], calres)
    fig_policies(res)
    fig_sensitivity(res)
    print("figures written to", C.FIGURES)
