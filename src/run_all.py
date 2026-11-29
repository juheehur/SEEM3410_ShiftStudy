"""Rebuild everything from data/raw: preprocessing, inputs, calibration, experiments, figures.
Run from the project root: python src/run_all.py   (about 4-5 minutes on a laptop)
"""
import runpy
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
STEPS = ["preprocess.py", "inputs.py", "sim.py", "calibrate.py", "experiments.py", "figures.py"]

if __name__ == "__main__":
    t0 = time.time()
    for step in STEPS:
        print(f"\n=== {step} ===", flush=True)
        runpy.run_path(str(SRC / step), run_name="__main__")
    print(f"\nall steps done in {time.time() - t0:.0f} s")
