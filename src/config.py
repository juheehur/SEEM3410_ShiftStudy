"""Paths, analysis window, seeds, run lengths and policy definitions."""
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
RESULTS = ROOT / "results"
FIGURES = ROOT / "figures"

TZ = "Asia/Seoul"
# Current operating regime: single-approval rule since 2026-09-23.
REGIME_START = pd.Timestamp("2026-09-23 00:00", tz=TZ)
SNAPSHOT = pd.Timestamp("2026-11-29 15:54:36", tz=TZ)
# Eight full Monday-Sunday weeks inside the regime, used for arrival rates.
FULL_WEEKS = (pd.Timestamp("2026-09-28 00:00", tz=TZ), pd.Timestamp("2026-11-23 00:00", tz=TZ))
# Weekday public holidays in the regime (Chuseok, substitute for Gaecheonjeol, Hangul Day).
HOLIDAYS = ["2026-09-24", "2026-09-25", "2026-10-05", "2026-10-09"]

OFFICIAL_START, OFFICIAL_END = 10, 19   # COMPANY FACT: current shift, Mon-Fri, both reviewers
REVIEW_MIN = 35.0        # COMPANY FACT: about 35 min of reviewer time per upload (base handling mean)
COMPANY_HOLD = dict(hold_p=0.32, hold_p_final=0.32, hold_mean_h=2.75 * 24)  # company estimate (sensitivity)
SLA_HOURS = 48
BATCH_WINDOW_MIN = 60
NORMAL_MIN, NORMAL_MAX = 1.0, 14 * 24 * 60   # minutes, same cut as data/processed/normal

# Simulation run lengths (weeks) and seeds.
WARMUP_WEEKS = 2
MEASURE_WEEKS = 26
DRAIN_WEEKS = 4
REPS = 30
SEED = 34102026          # policy comparison and sensitivity
SEED_CALIB = 34102027    # calibration (separate streams)
CALIB_REPS = 10

# Policies. Each reviewer is a list of (weekdays, start hour, end hour); 0 = Monday.
WEEKDAYS = (0, 1, 2, 3, 4)
POLICIES = {
    "B0": dict(label="Current: both Mon-Fri 10-19",
               shifts=[[(WEEKDAYS, 10, 19)], [(WEEKDAYS, 10, 19)]]),
    "P1": dict(label="Late shift: B Mon-Fri 13-22",
               shifts=[[(WEEKDAYS, 10, 19)], [(WEEKDAYS, 13, 22)]]),
    "P2": dict(label="Tue-Sat: B Tue-Sat 10-19",
               shifts=[[(WEEKDAYS, 10, 19)], [((1, 2, 3, 4, 5), 10, 19)]]),
    "P3": dict(label="Wed-Sun: B Wed-Sun 10-19",
               shifts=[[(WEEKDAYS, 10, 19)], [((2, 3, 4, 5, 6), 10, 19)]]),
    "P4": dict(label="Wed-Sun late: B Wed-Sun 13-22",
               shifts=[[(WEEKDAYS, 10, 19)], [((2, 3, 4, 5, 6), 13, 22)]]),
    # Calibrated reviewers already check about every 1.5 h at random; P5 makes it a fixed hourly
    # check per reviewer, staggered by 30 min, so the desk looks at the queue every 30 min.
    "P5": dict(label="Current hours, hourly checks each",
               shifts=[[(WEEKDAYS, 10, 19)], [(WEEKDAYS, 10, 19)]], fixed_checks=True, check_every_h=1),
    "REF": dict(label="Reference: +1 reviewer Mon-Fri 10-19",
                shifts=[[(WEEKDAYS, 10, 19)], [(WEEKDAYS, 10, 19)], [(WEEKDAYS, 10, 19)]]),
}
