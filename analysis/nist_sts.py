"""Thin wrapper around the official NIST SP 800-22 Statistical Test Suite
(sts-2.1.2, built by analysis/get_sts.sh into .tools/).

Default parameters, as in the manuscript: block frequency M=128, (non)overlapping
template m=9, approximate entropy m=10, serial m=16, linear complexity M=500.
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

SIM_ROOT = Path(__file__).resolve().parents[1]
STS_DIR = SIM_ROOT / ".tools" / "sts-2.1.2" / "sts-2.1.2"

TESTS = ["Frequency", "BlockFrequency", "CumulativeSums", "Runs", "LongestRun", "Rank", "FFT",
         "NonOverlappingTemplate", "OverlappingTemplate", "Universal", "ApproximateEntropy",
         "RandomExcursions", "RandomExcursionsVariant", "LinearComplexity", "Serial"]

# The p-value reported in Table "Results of the NIST Test" of the manuscript for
# tests that produce several: index into results.txt
#   CumulativeSums: forward, reverse; RandomExcursions: states -4..-1,+1..+4
#   (x=+1 -> 4); RandomExcursionsVariant: states -9..-1,+1..+9 (x=-1 -> 8);
#   NonOverlappingTemplate: first template; Serial: first p-value.
PAPER_ROWS = [
    ("Frequency", "Frequency", 0),
    ("Block Frequency (m=128)", "BlockFrequency", 0),
    ("Cusum-Forward", "CumulativeSums", 0),
    ("Cusum-Reverse", "CumulativeSums", 1),
    ("Runs", "Runs", 0),
    ("Long Runs of Ones", "LongestRun", 0),
    ("Rank", "Rank", 0),
    ("Spectral DFT", "FFT", 0),
    ("NonOverlapping Templates (m=9)", "NonOverlappingTemplate", 0),
    ("Overlapping Templates (m=9)", "OverlappingTemplate", 0),
    ("Universal", "Universal", 0),
    ("Approximate Entropy (m=10)", "ApproximateEntropy", 0),
    ("Random Excursions (x=+1)", "RandomExcursions", 4),
    ("Random Excursions Variant (x=-1)", "RandomExcursionsVariant", 8),
    ("Linear Complexity (M=500)", "LinearComplexity", 0),
    ("Serial (m=16)", "Serial", 0),
]

PAPER_PVALUES = [0.499458, 0.772079, 0.685654, 0.606740, 0.993137, 0.672818, 0.306150, 0.563322,
                 0.994830, 0.289934, 0.786586, 0.189463, 0.748246, 0.475769, 0.252156, 0.613709]


def available() -> bool:
    return (STS_DIR / "assess").exists()


def run(bits: str) -> dict[str, list[float]]:
    """Run all 15 tests on one ASCII bit string; returns test -> list of p-values
    (empty list when the test is not applicable, e.g. random excursions with
    too few cycles)."""
    if not available():
        raise RuntimeError(f"NIST STS not built in {STS_DIR}; run analysis/get_sts.sh")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        shutil.copy(STS_DIR / "assess", tmp)
        shutil.copytree(STS_DIR / "templates", tmp / "templates")
        shutil.copytree(STS_DIR / "experiments", tmp / "experiments")
        subprocess.run(["sh", "create-dir-script"], cwd=tmp / "experiments",
                       capture_output=True)
        (tmp / "bits.txt").write_text(bits)
        # input file, apply all tests, keep default parameters, 1 bitstream, ASCII
        stdin = f"0\n{tmp / 'bits.txt'}\n1\n0\n1\n0\n"
        # assess returns 1 on success (sts-2.1.2 assess.c), so check its output
        p = subprocess.run(["./assess", str(len(bits))], cwd=tmp, input=stdin, text=True,
                           capture_output=True)
        if "Statistical Testing Complete" not in p.stdout:
            raise RuntimeError(f"NIST STS failed:\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
        out = {}
        for t in TESTS:
            d = tmp / "experiments" / "AlgorithmTesting" / t
            stats = (d / "stats.txt").read_text() if (d / "stats.txt").exists() else ""
            if "NOT APPLICABLE" in stats.upper():
                out[t] = []          # STS writes 0.0 p-values in this case
                continue
            vals = (d / "results.txt").read_text().split() if (d / "results.txt").exists() else []
            out[t] = [float(v) for v in vals if v.replace(".", "", 1).isdigit()]
        return out


def paper_rows(res: dict[str, list[float]]) -> list[tuple[str, float | None]]:
    rows = []
    for label, test, idx in PAPER_ROWS:
        vals = res.get(test, [])
        rows.append((label, vals[idx] if idx < len(vals) else None))
    return rows


def summary(res: dict[str, list[float]], alpha: float = 0.01) -> dict:
    """Pass counts over every p-value produced (all templates, all states)."""
    allp = [p for t in TESTS for p in res.get(t, [])]
    return {
        "n_pvalues": len(allp),
        "n_pass": sum(p >= alpha for p in allp),
        "tests_failed": [t for t in TESTS if any(p < alpha for p in res.get(t, []))],
        "tests_not_applicable": [t for t in TESTS if not res.get(t)],
    }
