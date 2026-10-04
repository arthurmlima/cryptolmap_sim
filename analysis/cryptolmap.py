"""Encryption models and security metrics of the cryptolmap image cipher.

Two models produce cipher images:

* ``ReferenceModel``: the gcc implementation of the manuscript algorithm
  (``common/main.cpp``, IEEE double precision on the host CPU, mu' = 128,
  mu'' = 256).
* ``BoardModel``: bit-exact model of the HW/SW board. The FPGA part is the
  Vitis HLS C-simulation executable of the kernel (validated against C/RTL
  co-simulation) or the stored co-simulation outputs; the ARM part is the
  board source ``sw/appcpp/src/encrypto.cpp`` compiled for aarch64/newlib and
  run under qemu (see ``board_exact/``).

Every encryption returns a dict of uint8 HxW arrays ``plain``, ``permuted``,
``keystream`` and ``cipher`` plus ``position`` (int64 H*W: index in the
flattened plain image of each pixel of the flattened permuted image).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.stats import norm

SIM_ROOT = Path(__file__).resolve().parents[1]
H = W = 512
N_PIX = H * W

# file name in Images/ -> name used in the manuscript
IMAGES = {
    "plane": "Airplane",
    "baboon": "Baboon",
    "couple": "Couple",
    "gray": "Gray",
    "lake": "Sailboat",
    "tank": "Tank",
}


def load_image(name: str) -> np.ndarray:
    img = np.array(Image.open(SIM_ROOT / "Images" / f"{name}.tif"))
    assert img.shape == (H, W) and img.dtype == np.uint8, (name, img.shape, img.dtype)
    return img


def initial_conditions(img: np.ndarray) -> dict:
    """x0' and x0'' of the manuscript (Steps 4, 5, 11) and whether they are
    dyadic rationals j/2^k with k <= 7. Both are (const*16000 + S)/16000 with
    16000 = 2^7 * 125, so 1 hash in 125 gives such a value for each map. With
    mu' = 2^7 and mu'' = 2^8 the two interval extensions are then computed
    exactly and never separate: S_1 = 0 (no permutation) or S_2 = 0 (keystream
    of zeros)."""
    import hashlib
    d = hashlib.sha256(img.astype(np.uint8).tobytes()).digest()
    s1, s2 = sum(d[:16]), sum(d[16:])
    return {"hash_sum_1": s1, "hash_sum_2": s2,
            "x0_perm": (1600 + s1) / 16000, "x0_diff": (4800 + s2) / 16000,
            "x0_perm_dyadic": (1600 + s1) % 125 == 0, "x0_diff_dyadic": (4800 + s2) % 125 == 0}


def decrypt(cipher: np.ndarray, keystream: np.ndarray, position: np.ndarray) -> np.ndarray:
    """Inverse of permutation + XOR (Steps 9 and 16 of the manuscript)."""
    flat = (cipher.reshape(-1) ^ keystream.reshape(-1))
    plain = np.empty(N_PIX, np.uint8)
    plain[position] = flat
    return plain.reshape(H, W)


def _read_text_image(path: Path) -> np.ndarray:
    return np.array(path.read_text().split(), dtype=np.int64)


class ReferenceModel:
    """gcc / double precision implementation of the manuscript (common/main.cpp)."""

    name = "reference"

    def __init__(self, build_dir: Path):
        self.build_dir = Path(build_dir)
        self.build_dir.mkdir(parents=True, exist_ok=True)

    def _exe(self, diff_ic_delta: str) -> Path:
        # '-' and '+' must give different names: (-POW(10,-14)) vs (+POW(10,-14))
        tag = "".join(c if c.isalnum() else {"-": "m", "+": "p"}.get(c, "_") for c in diff_ic_delta)
        exe = self.build_dir / f"{self.name}_{tag}"
        if not exe.exists():
            subprocess.run(
                [str(SIM_ROOT / "common" / "build_reference.sh"), str(exe), str(self.build_dir),
                 f"-DDIFF_IC_DELTA={diff_ic_delta}"],
                check=True)
        return exe

    def prepare(self, deltas=("0.0",)):
        for d in deltas:
            self._exe(d)

    def encrypt(self, img: np.ndarray, diff_ic_delta: str = "0.0") -> dict:
        exe = self._exe(diff_ic_delta)
        with tempfile.TemporaryDirectory(dir=self.build_dir) as work:
            work = Path(work)
            (work / "Text").mkdir()
            img.astype(np.uint8).tofile(work / "plain.raw")
            log = subprocess.run([str(exe), "plain.raw"], cwd=work, check=True,
                                 capture_output=True, text=True).stdout
            out = {k: _read_text_image(work / "Text" / f"{f}.image")
                   for k, f in [("plain", "plain"), ("permuted", "permuted"), ("cipher", "cipher"),
                                ("keystream", "precipher"), ("position", "pixel_position")]}
        res = {k: v.astype(np.uint8).reshape(H, W) for k, v in out.items() if k != "position"}
        res["position"] = out["position"]
        res["log"] = log
        return res


class BoardModel:
    """Bit-exact model of the board (PL via Vitis HLS models, PS via aarch64/qemu)."""

    name = "board"

    def __init__(self, build_dir: Path):
        self.build_dir = Path(build_dir)
        self.build_dir.mkdir(parents=True, exist_ok=True)
        self.script = SIM_ROOT / "board_exact" / "scripts" / "encrypt_board.sh"

    def prepare(self):
        subprocess.run([str(SIM_ROOT / "board_exact" / "scripts" / "build_ps.sh")], check=True)
        # builds the PL model executable once, before parallel use
        dummy = np.zeros((H, W), np.uint8)
        self.encrypt(dummy)

    def encrypt(self, img: np.ndarray, diff_delta: str = "0", pl: str = "model", name: str | None = None,
                keep: Path | None = None) -> dict:
        work = Path(tempfile.mkdtemp(dir=self.build_dir))
        try:
            raw = work / f"{name or 'plain'}.raw"
            img.astype(np.uint8).tofile(raw)
            out = work / "out"
            subprocess.run([str(self.script), "-p", pl, "-d", str(diff_delta), str(raw), str(out)],
                           check=True, capture_output=True, text=True)
            rd = lambda f, dt=np.uint8: np.fromfile(out / f, dt)
            res = {
                "plain": rd("plain.raw").reshape(H, W),
                "permuted": rd("permuted.raw").reshape(H, W),
                "cipher": rd("cipher.raw").reshape(H, W),
                "keystream": rd("keystream.bin").reshape(H, W),
                "position": rd("pixel_position.bin", np.int32).astype(np.int64),
                "s1": rd("s1.bin", np.float64),
                "m_perm": (out / "m_perm.txt").read_text().split()[1],
                "pl_log": (out / "pl.log").read_text() if (out / "pl.log").exists() else "",
            }
            if keep is not None:
                keep = Path(keep)
                if keep.exists():
                    shutil.rmtree(keep)
                shutil.copytree(out, keep)
            return res
        finally:
            shutil.rmtree(work, ignore_errors=True)


# --------------------------------------------------------------------------
# metrics (same definitions as the MATLAB scripts of this repository)
# --------------------------------------------------------------------------

def entropy(img: np.ndarray) -> float:
    """Shannon entropy in bits (Entropy_histogram_correlation/myentropy.m)."""
    c = np.bincount(img.reshape(-1), minlength=256)
    p = c[c > 0] / img.size
    return float(-(p * np.log2(p)).sum())


def _pearson(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.corrcoef(a.reshape(-1).astype(float), b.reshape(-1).astype(float))[0, 1])


def correlation(img: np.ndarray) -> dict:
    """Adjacent-pixel correlation over all pixel pairs, as corrcoef() in main.m."""
    a = img.astype(float)
    return {
        "H": _pearson(a[:, :-1], a[:, 1:]),
        "V": _pearson(a[:-1, :], a[1:, :]),
        "D": _pearson(a[:-1, :-1], a[1:, 1:]),
    }


def chi2_uniform(img: np.ndarray) -> float:
    """Chi-square statistic of the histogram against the uniform distribution
    (255 degrees of freedom, 5% critical value 293.25)."""
    c = np.bincount(img.reshape(-1), minlength=256).astype(float)
    e = img.size / 256
    return float(((c - e) ** 2 / e).sum())


CHI2_CRIT_005 = 293.2478


def npcr_uaci(a: np.ndarray, b: np.ndarray, L: int = 255) -> dict:
    """NPCR / UACI scores (in %) and p-values, Differential_analysis/NPCR_and_UACI.m
    (Wu, Noonan & Agaian, 2011)."""
    a = a.astype(float).reshape(-1)
    b = b.astype(float).reshape(-1)
    n = a.size
    npcr = float((a != b).mean())
    uaci = float(np.abs(a - b).mean() / L)
    npcr_mu, npcr_var = L / (L + 1), (L / (L + 1) ** 2) / n
    uaci_mu = (L + 2) / (L * 3 + 3)
    uaci_var = ((L + 2) * (L ** 2 + 2 * L + 3) / 18 / (L + 1) ** 2 / L) / n
    p_u = norm.cdf(uaci, uaci_mu, np.sqrt(uaci_var))
    return {
        "npcr": 100 * npcr,
        "uaci": 100 * uaci,
        "npcr_p": float(norm.cdf(npcr, npcr_mu, np.sqrt(npcr_var))),
        "uaci_p": float(2 * min(p_u, 1 - p_u)),
    }


def npcr_uaci_critical(alpha: float = 0.05, n: int = N_PIX, L: int = 255) -> dict:
    """Critical values of Wu et al. (NPCR lower bound, UACI interval), in %."""
    npcr_mu, npcr_sd = L / (L + 1), np.sqrt((L / (L + 1) ** 2) / n)
    uaci_mu = (L + 2) / (L * 3 + 3)
    uaci_sd = np.sqrt(((L + 2) * (L ** 2 + 2 * L + 3) / 18 / (L + 1) ** 2 / L) / n)
    z1, z2 = norm.ppf(1 - alpha), norm.ppf(1 - alpha / 2)
    return {
        "npcr_min": 100 * (npcr_mu - z1 * npcr_sd),
        "uaci_lo": 100 * (uaci_mu - z2 * uaci_sd),
        "uaci_hi": 100 * (uaci_mu + z2 * uaci_sd),
        "npcr_mean": 100 * npcr_mu,
        "uaci_mean": 100 * uaci_mu,
    }


def diff_rate(a: np.ndarray, b: np.ndarray) -> float:
    """Key-sensitivity 'Diff' of the manuscript (= NPCR), in %."""
    return 100.0 * float((a.reshape(-1) != b.reshape(-1)).mean())


def eventual_period(seq: np.ndarray) -> tuple[int | None, int | None]:
    """Smallest p such that seq[i] == seq[i+p] for every i >= start, with the
    periodic regime covering at least 4 periods. Returns (p, start) or (None, None)."""
    s = np.asarray(seq)
    n = s.size
    for p in range(1, n // 4 + 1):
        eq = s[:-p] == s[p:]
        # length of the run of equalities that ends at the last position
        if not eq[-1]:
            continue
        bad = np.flatnonzero(~eq)
        start = int(bad[-1] + 1) if bad.size else 0
        if n - start >= 4 * p:
            return p, start
    return None, None


def psnr(a: np.ndarray, b: np.ndarray) -> float:
    mse = float(((a.astype(float) - b.astype(float)) ** 2).mean())
    return float("inf") if mse == 0 else 10 * np.log10(255.0 ** 2 / mse)


# --------------------------------------------------------------------------
# noise models equivalent to MATLAB imnoise (used by Noise/main.m)
# --------------------------------------------------------------------------

def salt_pepper(img: np.ndarray, density: float, rng: np.random.Generator) -> np.ndarray:
    out = img.copy()
    u = rng.random(img.shape)
    out[u < density / 2] = 0
    out[(u >= density / 2) & (u < density)] = 255
    return out


def gaussian(img: np.ndarray, var: float, rng: np.random.Generator) -> np.ndarray:
    x = img.astype(float) / 255 + rng.normal(0.0, np.sqrt(var), img.shape)
    return np.clip(np.round(np.clip(x, 0, 1) * 255), 0, 255).astype(np.uint8)


def bits_of(keystream: np.ndarray, order: str = "byte") -> str:
    """Keystream as a string of '0'/'1' for NIST STS.
    order='byte'      MSB-first bits of each byte, bytes in sequence;
    order='bitplane'  what NIST/main.m originally wrote (fprintf of the
                      dec2bin char matrix is column-major: bit plane 7 of all
                      bytes, then bit plane 6, ...)."""
    b = np.unpackbits(keystream.reshape(-1, 1).astype(np.uint8), axis=1)
    b = b.reshape(-1) if order == "byte" else b.T.reshape(-1)
    return (b + ord("0")).astype(np.uint8).tobytes().decode()


def cpu_count() -> int:
    return max(1, (os.cpu_count() or 2) - 2)
