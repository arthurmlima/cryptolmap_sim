#!/usr/bin/env python3
"""Section 2 of the manuscript: dynamics of the modified logistic map
x_{n+1} = [mu x_n (1 - x_n)] mod 1, in IEEE double precision (numpy).

    python3 analysis/dynamics.py

  * Eq. (1) example: logistic map with mu = 4.1, x0 = 0.5 leaves [0, 1];
  * Fig. 1: return maps for mu = 4, 128, 256;
  * Fig. 2 / Fig. 3: bifurcation diagram and Lyapunov exponent over
    0-4, 12-16, 126-130, 254-258;
  * Table 1: Lyapunov exponent lambda = mean ln|mu (1 - 2 x_n)| for
    mu = 4 ... 2048 (256 random initial conditions, 1,000 transient iterations,
    50,000 iterations each);
  * Eqs. (4)-(5) and Fig. 4: mu = 399/100, x0 = 100/399 (exact fixed point
    299/399) iterated with the interval extensions of Eq. (2) and Eq. (6).

Writes results/dynamics.json and results/figures/dynamics_*.png.
"""
from __future__ import annotations

import json
from fractions import Fraction

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import cryptolmap as cl  # noqa: E402

RESULTS = cl.SIM_ROOT / "results"
FIG = RESULTS / "figures"
PAPER_TABLE1 = {4: 0.693, 8: 1.297, 16: 1.916, 32: 2.575, 64: 3.211, 128: 3.890, 256: 4.568,
                512: 5.263, 1024: 5.953, 2048: 6.657}
RANGES = [(0, 4), (12, 16), (126, 130), (254, 258)]
YLIM = {(0, 4): (-6, 2), (12, 16): (-4, 2.5), (126, 130): (-2, 5), (254, 258): (-2, 5)}   # axes of Fig. 3


def f_ext1(mu, x):
    """Eq. (2): [mu x (1 - x)] mod 1 (C fmod/modf semantics for x >= 0)."""
    return np.fmod(mu * x * (1.0 - x), 1.0)


def f_ext2(mu, y):
    """Eq. (6): (mu y - mu y^2) mod 1, y^2 = y*y."""
    return np.fmod(mu * y - mu * (y * y), 1.0)


def lyapunov(mu, x0, n_trans=1000, n=50000):
    x = np.array(x0, dtype=np.float64)
    mu = np.asarray(mu, dtype=np.float64)
    for _ in range(n_trans):
        x = f_ext1(mu, x)
    acc = np.zeros_like(x)
    for _ in range(n):
        acc += np.log(np.abs(mu * (1.0 - 2.0 * x)) + 1e-300)
        x = f_ext1(mu, x)
    return acc / n


def eq1_example():
    x, seq = 0.5, [0.5]
    for _ in range(6):
        x = 4.1 * x * (1.0 - x)
        seq.append(x)
    return seq


def fixed_point_example(n=200):
    mu = 399.0 / 100.0
    x0 = 100.0 / 399.0
    # exact arithmetic: Eqs. (4)-(5)
    muq, xq = Fraction(399, 100), Fraction(100, 399)
    x1q = (muq * xq * (1 - xq)) % 1
    x2q = (muq * x1q * (1 - x1q)) % 1
    x = np.empty(n + 1)
    y = np.empty(n + 1)
    x[0] = y[0] = x0
    for i in range(n):
        x[i + 1] = np.fmod(mu * x[i] * (1.0 - x[i]), 1.0)
        y[i + 1] = np.fmod(mu * y[i] - mu * (y[i] * y[i]), 1.0)
    d = np.abs(x - y)
    first = int(np.argmax(d > 0)) if (d > 0).any() else None
    sep = int(np.argmax(d > 1e-3)) if (d > 1e-3).any() else None
    x_const = bool(np.all(x[1:] == x[1]))
    return {"mu": mu, "x0": x0, "exact_x1": str(x1q), "exact_x2": str(x2q),
            "double_x1": float(x[1]), "x_constant_after_first_iteration": x_const,
            "x_distinct_values": int(np.unique(x).size),
            "first_iteration_x_ne_y": first, "first_iteration_abs_diff_gt_1e-3": sep,
            "x": x.tolist(), "y": y.tolist()}


def main():
    FIG.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(2024)
    out = {"eq1_example": eq1_example()}

    # Table 1
    table = {}
    for mu in PAPER_TABLE1:
        lam = lyapunov(float(mu), rng.uniform(0.01, 0.99, 256))
        table[mu] = {"paper": PAPER_TABLE1[mu], "computed": float(lam.mean()), "std_over_ic": float(lam.std()),
                     "ln_mu_minus_1": float(np.log(mu) - 1.0)}
    out["table1"] = table

    # Fig. 1 return maps
    fig, axs = plt.subplots(1, 3, figsize=(10, 3.3))
    for ax, mu in zip(axs, (4.0, 128.0, 256.0)):
        x = rng.uniform(0.01, 0.99)
        for _ in range(100):
            x = f_ext1(mu, x)
        xs = np.empty(5001)
        xs[0] = x
        for i in range(5000):
            xs[i + 1] = f_ext1(mu, xs[i])
        ax.plot(xs[:-1], xs[1:], ",k", alpha=0.6)
        ax.set_title(f"mu = {mu:g}", fontsize=9)
        ax.set_xlabel("x_n"); ax.set_ylabel("x_n+1")
        ax.set_xlim(0, 1); ax.set_ylim(0, 1)
    fig.suptitle("Fig. 1 (reproduced): return maps of the modified logistic map", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIG / "dynamics_return_maps.png", dpi=130)
    plt.close(fig)

    # Fig. 2 bifurcation, Fig. 3 Lyapunov spectrum
    fig2, axs2 = plt.subplots(2, 2, figsize=(9, 6.5))
    fig3, axs3 = plt.subplots(2, 2, figsize=(9, 6.5))
    spectrum = {}
    for ax2, ax3, (a, b) in zip(axs2.flat, axs3.flat, RANGES):
        mus = np.linspace(a, b, 1600)
        x = np.full_like(mus, 0.3141592653589793)
        for _ in range(1000):
            x = f_ext1(mus, x)
        pts = []
        for _ in range(150):
            x = f_ext1(mus, x)
            pts.append(x.copy())
        pts = np.array(pts)
        ax2.plot(np.repeat(mus[None, :], pts.shape[0], 0).ravel(), pts.ravel(), ",k", alpha=0.25)
        ax2.set_title(f"{a} <= mu <= {b}", fontsize=9); ax2.set_xlabel("mu"); ax2.set_ylabel("x")
        lam = lyapunov(mus, np.full_like(mus, 0.3141592653589793), n_trans=500, n=4000)
        ax3.plot(mus, np.clip(lam, *YLIM[(a, b)]), ",k")
        ax3.axhline(0, color="r", lw=0.8)
        ax3.set_ylim(*YLIM[(a, b)])
        ax3.set_title(f"{a} <= mu <= {b}", fontsize=9); ax3.set_xlabel("mu"); ax3.set_ylabel("Lyapunov exponent")
        neg = mus[lam <= 0]
        spectrum[f"{a}-{b}"] = {"max": float(lam.max()), "share_positive": float((lam > 0).mean()),
                                "mu_nonpositive_min": float(neg.min()) if neg.size else None,
                                "mu_nonpositive_max": float(neg.max()) if neg.size else None,
                                "nonpositive_mu": [round(float(m), 4) for m in neg] if neg.size < 40 else None}
    out["spectrum"] = spectrum
    fig2.suptitle("Fig. 2 (reproduced): bifurcation diagrams", fontsize=10)
    fig3.suptitle("Fig. 3 (reproduced): Lyapunov exponent (values below the axis are drawn on it)", fontsize=10)
    for f, name in ((fig2, "dynamics_bifurcation.png"), (fig3, "dynamics_lyapunov.png")):
        f.tight_layout()
        f.savefig(FIG / name, dpi=110)
        plt.close(f)

    # Eqs. (4)-(5), Fig. 4
    fp = fixed_point_example()
    out["fixed_point"] = {k: v for k, v in fp.items() if k not in ("x", "y")}
    x, y = np.array(fp["x"]), np.array(fp["y"])
    fig, axs = plt.subplots(1, 3, figsize=(11, 3.2))
    n = np.arange(x.size)
    axs[0].plot(n, x, "k", lw=0.8); axs[0].set_title("(a) x_n, Eq. (2)", fontsize=9)
    axs[1].plot(n, y, "k", lw=0.8); axs[1].set_title("(b) y_n, Eq. (6)", fontsize=9)
    axs[2].plot(n, np.abs(x - y), "k", lw=0.8); axs[2].set_title("(c) |x_n - y_n|", fontsize=9)
    for ax in axs:
        ax.set_xlabel("N")
    fig.suptitle("Fig. 4 (reproduced): mu = 399/100, x0 = y0 = 100/399, IEEE double", fontsize=10)
    fig.tight_layout()
    fig.savefig(FIG / "dynamics_fixed_point.png", dpi=130)
    plt.close(fig)

    (RESULTS / "dynamics.json").write_text(json.dumps(out, indent=1))
    print("Eq. (1) example:", " -> ".join(f"{v:.4f}" for v in out["eq1_example"]))
    print("Table 1:  mu   paper  computed  (ln mu - 1)")
    for mu, v in table.items():
        print(f"      {mu:5d}  {v['paper']:.3f}  {v['computed']:.3f}  ({v['ln_mu_minus_1']:.3f})")
    print("Eqs. (4)-(5), Fig. 4:", json.dumps(out["fixed_point"]))
    print("Lyapunov spectrum:", json.dumps(spectrum))


if __name__ == "__main__":
    main()
