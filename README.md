# SEEM3410 Team Project — Same Hours, Different Shifts

Discrete-event simulation of Manjeso's creative-review desk: with the same 90 paid reviewer-hours per
week, how much does moving reviewer shifts reduce the time uploads wait for a decision?

Team: CHEN Lap To (1155236508), HUR Juhee (1155174175)

## Main result
Same 90 paid hours per week, 30 replications, paired 95% CIs. The measure is the share of uploads whose stage
is decided within 48 h (creator's view). Reviewer time per upload is the company's figure, 35 min.

| Policy | 48 h share | vs current | Monday 10:00 backlog |
|---|---:|---:|---:|
| B0 Current: both Mon–Fri 10–19 | 78.5% | — | 27.8 |
| P3 Reviewer B Wed–Sun 10–19 | 82.0% | +3.5 ± 0.2 pts | 17.0 |
| P4 Reviewer B Wed–Sun 13–22 | 82.0% | +3.5 ± 0.2 pts | 15.7 |
| P2 Reviewer B Tue–Sat 10–19 | 81.2% | +2.7 ± 0.2 pts | 22.9 |
| P1 Reviewer B Mon–Fri 13–22 | 79.1% | +0.6 ± 0.1 pts | 27.0 |
| P5 Current hours, hourly checks each | 78.3% | −0.2 pts | 26.3 |
| REF +1 reviewer Mon–Fri 10–19 (135 h) | 78.8% | +0.3 ± 0.1 pts | 27.7 |

P3 stays the best same-hours policy in every one-at-a-time sensitivity scenario, including the company's own
hold estimate (32%, 2.75 days) and no informal checks. A third weekday reviewer beats P3 only when the desk
is busy. At 35 min per upload that happens between 1.5x and 1.75x today's volume (about 160–185 uploads a
week, against 106 on average and 153–189 in the three peak weeks), where paid-hour utilisation under the
current shifts reaches about 0.65–0.75. At 52 min it happens near today's volume; at 18 min not up to 2.5x.

Validation (not fitted): the model gives 81.4% of script/sketch uploads decided within 48 h against 83.5%
observed, 65.4% within 24 h against 69.1%, and Manjeso decides first in 57.5% against 58.6%. It places far
fewer Manjeso decisions on weekday evenings than observed (6% against 26%), a known limitation.

## Deliverables
| File | What it is |
|---|---|
| `report/SEEM3410_Report.pdf` | Final report, 7 pages |
| `presentation/Same Hours, Different Shifts.pptx` | 10-minute deck: 12 slides plus a 7-slide appendix, speaker notes included |
| `presentation/Same Hours, Different Shifts.pdf` | The same deck as PDF |
| `presentation/speaker_script.md` | Speaker script by slide. HUR Juhee presents slides 1–4 and 10–12; CHEN Lap To presents slides 5–9 |
| `SEEM3410_ShiftStudy_code.zip` | Submission package: code, data and this README |

## Requirements
Python 3.12 with `pip install -r requirements.txt` (numpy 2.3, scipy 1.16, pandas 2.3, matplotlib 3.10).

## Run
```bash
python src/run_all.py
```
This rebuilds everything from `data/raw/` in about 4 minutes (the report is a separate step). The individual
steps, in order:

| Step | Command | Output |
|---|---|---|
| Preprocessing (typing, flags, analysis samples) | `python src/preprocess.py` | `data/processed/` |
| Input analysis | `python src/inputs.py` | `results/inputs.json` |
| Event-logic hand trace | `python src/sim.py` | prints `hand trace passed` |
| Calibration, validation, warm-up (Welch) | `python src/calibrate.py` | `results/calibration.json` |
| Policies, sensitivity, thresholds | `python src/experiments.py` | `results/results.json`, `results/run_log.txt` |
| Figures | `python src/figures.py` | `figures/*.png`, `figures/*.svg` |
| Report (needs Google Chrome) | `python src/build_report.py` | `report/SEEM3410_Report.pdf` (+ `.html`) |

## Seeds and run settings (`src/config.py`)
- Policy comparison and sensitivity: replication *r* uses child *r* of `SeedSequence(34102026).spawn(30)`.
  Inside a replication, six streams are spawned: arrivals, advertiser, handling time, holds, informal
  checks and reviewer sittings.
- Calibration: `SeedSequence(34102027)` (10 replications per grid point, 30 fresh ones for validation).
  The threshold scan uses `SeedSequence(34102033)` with 15 replications.
- Each run: 2 warm-up weeks, 26 measured weeks, 4 drain weeks (no measured upload is left undecided).
- Common random numbers: uploads, advertiser decisions, handling times, holds and informal checks are
  drawn before the run, so every policy sees the same inputs within a replication. Differences are
  paired by replication.

## Data
`data/raw/` holds Manjeso's production-database extract for 2026-07-01 to 2026-11-29 (KST). IDs are
pseudonymous codes. `data_dictionary.csv`, `data_quality_report.md` and `missing_data_report.csv`
describe it. `src/preprocess.py` never deletes rows. It adds 0/1 sample columns instead; the rules are
in its docstring and, in Korean, in `data/PREPROCESSING_ko.md`. The model uses the current regime only: uploads from 2026-09-23, the
date the single-approval rule started.

## File map
```
src/config.py       paths, window, seeds, run lengths, policy definitions
src/preprocess.py   raw extract -> typed tables and analysis samples (data/processed/)
src/inputs.py       arrival profile and batches, advertiser delay, handling time, informal checks, targets
src/sim.py          event-scheduling DES engine, measures, hand trace
src/calibrate.py    grid-search calibration, validation table, Welch warm-up data
src/experiments.py  policies with CRN and paired CIs, sensitivity, threshold scan
src/figures.py      report figures
src/build_report.py report HTML -> PDF (headless Chrome); every number is read from results/*.json
src/run_all.py      runs every step
```
