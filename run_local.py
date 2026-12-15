"""Run the whole pipeline locally, on Windows, macOS or Linux (no AWS needed).
  python run_local.py            # preprocess, train + evaluate, tier plans, figures
  python run_local.py --report   # also rebuild the report and slides
"""
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"


def run(args, cwd):
    print(f"\n>>> {' '.join(args)}", flush=True)
    subprocess.run([sys.executable] + args, cwd=cwd, check=True)


def main():
    t0 = time.time()
    run(["preprocess.py", "--input", "../data/raw", "--output", "../data/processed"], SRC)
    run(["train.py", "--train", "../data/processed", "--model-dir", "../models", "--output-dir", "../results/local"], SRC)
    for pop in ("Pop1", "Pop2"):
        run(["apply_tiering.py", "--raw", "../data/raw", "--model-dir", "../models", "--pop", pop,
             "--output", "../results/local"], SRC)
    run(["make_figures.py", "--results", "../results/local", "--out", "../figures"], SRC)
    if "--report" in sys.argv:
        run(["report/build_report.py"], ROOT)
        run(["report/build_slides.py"], ROOT)
    print(f"\nDone in {time.time() - t0:.0f} s. Results: results/local  Figures: figures  Report: report/")


if __name__ == "__main__":
    main()
