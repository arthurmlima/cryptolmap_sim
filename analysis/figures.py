"""Figures comparing the reference (gcc/double) and board-exact models.
Called by run_all.py; can be re-run alone:  python3 analysis/figures.py"""
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import cryptolmap as cl  # noqa: E402

RESULTS = cl.SIM_ROOT / "results"
BUILD = cl.SIM_ROOT / "build" / "analysis"
FIG = RESULTS / "figures"
LABEL = {"reference": "Reference (gcc, double)", "board": "Board-exact (FPGA RTL + ARM)"}
COLOR = {"reference": "#4C72B0", "board": "#C44E52"}


def _base(model, image):
    p = BUILD / f"{model}_{image}_base.npy"
    return np.load(p) if p.exists() else None  # plain, permuted, cipher, keystream


def _csv(path: Path):
    if not path.exists():
        return []
    with open(path) as f:
        return list(csv.DictReader(f))


def _gray(ax, img, title):
    ax.imshow(img, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
    ax.set_title(title, fontsize=9)
    ax.set_xticks([]); ax.set_yticks([])


def encryption(models):
    fig, axes = plt.subplots(len(models), 3, figsize=(9, 3.1 * len(models)), squeeze=False)
    for i, m in enumerate(models):
        b = _base(m, "plane")
        if b is None:
            continue
        for j, (k, t) in enumerate([(0, "plain"), (1, "permuted"), (2, "cipher")]):
            _gray(axes[i, j], b[k], f"{LABEL[m]}\n{t}")
    fig.tight_layout()
    fig.savefig(FIG / "encryption_plane.png", dpi=110)
    plt.close(fig)


def keystream(models):
    fig, axes = plt.subplots(len(models), 3, figsize=(10, 3.4 * len(models)), squeeze=False)
    for i, m in enumerate(models):
        b = _base(m, "plane")
        if b is None:
            continue
        k = b[3]
        _gray(axes[i, 0], k, f"{LABEL[m]}\nkeystream as 512x512 image")
        _gray(axes[i, 1], k[-64:, -64:], "bottom-right 64x64 zoom")
        f = k.reshape(-1)
        ax = axes[i, 2]
        ax.plot(f[:-1], f[1:], ".", ms=1, alpha=0.3, color=COLOR[m])
        ax.set_xlim(0, 255); ax.set_ylim(0, 255)
        ax.set_title(f"return map, {np.unique(np.c_[f[:-1], f[1:]], axis=0).shape[0]} distinct pairs", fontsize=9)
        ax.set_xlabel("$K_n$"); ax.set_ylabel("$K_{n+1}$")
    fig.tight_layout()
    fig.savefig(FIG / "keystream_plane.png", dpi=110)
    plt.close(fig)


def keystream_series(models):
    fig, axes = plt.subplots(len(models), 1, figsize=(10, 2.3 * len(models)), squeeze=False)
    for i, m in enumerate(models):
        b = _base(m, "plane")
        if b is None:
            continue
        f = b[3].reshape(-1)[:1024]
        ax = axes[i, 0]
        ax.plot(f, lw=0.6, color=COLOR[m])
        per, start = cl.eventual_period(b[3].reshape(-1))
        txt = f"eventual period {per} from index {start}" if per else "no period within 262 144 bytes"
        if per:
            ax.axvline(start, color="k", ls="--", lw=0.8)
        ax.set_title(f"{LABEL[m]}: first 1024 keystream bytes (Airplane), {txt}", fontsize=9)
        ax.set_xlim(0, 1024); ax.set_ylim(0, 255)
    axes[-1, 0].set_xlabel("n")
    fig.tight_layout()
    fig.savefig(FIG / "keystream_series_plane.png", dpi=110)
    plt.close(fig)


def histograms(models):
    rows = ["plain"] + models
    imgs = list(cl.IMAGES)
    fig, axes = plt.subplots(len(rows), len(imgs), figsize=(2.3 * len(imgs), 1.9 * len(rows)), squeeze=False)
    for j, n in enumerate(imgs):
        for i, r in enumerate(rows):
            m = models[0] if r == "plain" else r
            b = _base(m, n)
            if b is None:
                continue
            img = b[0] if r == "plain" else b[2]
            c = np.bincount(img.reshape(-1), minlength=256)
            ax = axes[i, j]
            ax.bar(np.arange(256), c, width=1.0, color="0.4" if r == "plain" else COLOR[r])
            ax.set_xlim(0, 255); ax.set_xticks([]); ax.set_yticks([])
            sub = "plain" if r == "plain" else f"{r} cipher  $\\chi^2$={cl.chi2_uniform(img):.0f}"
            ax.set_title(f"{cl.IMAGES[n]}: {sub}", fontsize=7)
    fig.tight_layout()
    fig.savefig(FIG / "histograms.png", dpi=110)
    plt.close(fig)


def correlation(models):
    rows = [("plain", models[0], 0)] + [(f"{m} cipher", m, 2) for m in models]
    fig, axes = plt.subplots(len(rows), 3, figsize=(8, 2.6 * len(rows)), squeeze=False)
    rng = np.random.default_rng(0)
    for i, (title, m, k) in enumerate(rows):
        b = _base(m, "plane")
        if b is None:
            continue
        a = b[k].astype(int)
        pairs = {"horizontal": (a[:, :-1], a[:, 1:]), "vertical": (a[:-1, :], a[1:, :]),
                 "diagonal": (a[:-1, :-1], a[1:, 1:])}
        for j, (d, (x, y)) in enumerate(pairs.items()):
            idx = rng.choice(x.size, 5000, replace=False)
            ax = axes[i, j]
            ax.plot(x.reshape(-1)[idx], y.reshape(-1)[idx], ".", ms=1.5,
                    color="0.3" if k == 0 else COLOR[m])
            cc = np.corrcoef(x.reshape(-1), y.reshape(-1))[0, 1]
            ax.set_title(f"Airplane {title}, {d}\nCC = {cc:.4f}", fontsize=8)
            ax.set_xlim(0, 255); ax.set_ylim(0, 255); ax.set_xticks([0, 255]); ax.set_yticks([0, 255])
    fig.tight_layout()
    fig.savefig(FIG / "correlation_plane.png", dpi=110)
    plt.close(fig)


def npcr_uaci(models):
    crit = cl.npcr_uaci_critical(0.05)
    imgs = list(cl.IMAGES)
    fig, axes = plt.subplots(1, 2, figsize=(11, 3.6))
    for ax, key, lo, hi in [(axes[0], "npcr", crit["npcr_min"], None),
                            (axes[1], "uaci", crit["uaci_lo"], crit["uaci_hi"])]:
        for o, m in enumerate(models):
            runs = _csv(RESULTS / m / "npcr_uaci_runs.csv")
            data = [[float(r[key]) for r in runs if r["image"] == n] for n in imgs]
            pos = np.arange(len(imgs)) + (o - (len(models) - 1) / 2) * 0.35
            if any(data):
                bp = ax.boxplot([d if d else [np.nan] for d in data], positions=pos, widths=0.3,
                                patch_artist=True, showfliers=True, flierprops={"ms": 2})
                for p in bp["boxes"]:
                    p.set_facecolor(COLOR[m]); p.set_alpha(0.6)
                ax.plot([], [], "s", color=COLOR[m], label=LABEL[m])
        ax.axhline(lo, color="k", ls="--", lw=0.8, label="Wu et al. bound ($\\alpha$=0.05)")
        if hi:
            ax.axhline(hi, color="k", ls="--", lw=0.8)
        ax.set_xticks(range(len(imgs)), [cl.IMAGES[n] for n in imgs], fontsize=8)
        ax.set_ylabel(f"{key.upper()} (%)")
    axes[0].legend(fontsize=7, loc="lower left")
    fig.tight_layout()
    fig.savefig(FIG / "npcr_uaci.png", dpi=110)
    plt.close(fig)


def decrypted(models):
    cases = ["salt_pepper_0.125", "salt_pepper_0.25", "salt_pepper_0.5", "gaussian_0.001",
             "gaussian_0.01", "gaussian_0.1", "loss_256x256", "loss_512x256"]
    from PIL import Image
    fig, axes = plt.subplots(len(models), len(cases), figsize=(2.0 * len(cases), 2.3 * len(models)), squeeze=False)
    for i, m in enumerate(models):
        psnr = {r["case"]: float(r["psnr_db"]) for r in _csv(RESULTS / m / "noise_loss.csv")}
        for j, c in enumerate(cases):
            p = RESULTS / m / "images" / f"plane_{c}_decrypted.png"
            if p.exists():
                _gray(axes[i, j], np.array(Image.open(p)), f"{m}\n{c}\nPSNR {psnr.get(c, float('nan')):.1f} dB")
    fig.tight_layout()
    fig.savefig(FIG / "noise_loss_plane.png", dpi=100)
    plt.close(fig)


def key_sensitivity(models):
    from PIL import Image
    fig, axes = plt.subplots(len(models), 4, figsize=(10, 2.8 * len(models)), squeeze=False)
    for i, m in enumerate(models):
        ks = {}
        for r in _csv(RESULTS / m / "key_sensitivity.csv"):
            if r["image"] == "plane":
                ks["minus" if r["delta"].lstrip("(").startswith("-") else "plus"] = float(r["diff"])
        lab = ("$x_0''-10^{-14}$", "$x_0''+10^{-14}$")
        for j, (tag, l) in enumerate([("minus", lab[0]), ("plus", lab[1])]):
            for k, suf in enumerate(["", "_difference"]):
                p = RESULTS / m / "images" / f"plane_cipher_keysens_{tag}{suf}.png"
                if p.exists():
                    t = f"{m}: cipher, {l}" if not suf else f"difference, Diff = {ks.get(tag, float('nan')):.2f}%"
                    _gray(axes[i, 2 * j + k], np.array(Image.open(p)), t)
    fig.tight_layout()
    fig.savefig(FIG / "key_sensitivity_plane.png", dpi=100)
    plt.close(fig)


def make_all(models=("reference", "board")):
    models = [m for m in models if (RESULTS / m / "metrics.csv").exists()]
    if not models:
        return
    FIG.mkdir(parents=True, exist_ok=True)
    for f in (encryption, keystream, keystream_series, histograms, correlation, npcr_uaci, decrypted,
              key_sensitivity):
        f(models)
    print(f"figures written to {FIG}")


if __name__ == "__main__":
    make_all(["reference", "board"])
