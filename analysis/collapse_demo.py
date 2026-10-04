#!/usr/bin/env python3
"""Initial conditions that make the two interval extensions coincide.

x0' = 0.1 + mean(hash[0:16])/1000 = (1600 + S1)/16000 and
x0'' = 0.3 + mean(hash[16:32])/1000 = (4800 + S2)/16000, with 16000 = 2^7 * 125.
When 125 divides the numerator, x0 = j/2^k with k <= 7. With mu' = 128 = 2^7
and mu'' = 256 = 2^8 every operation of both interval extensions is then exact,
so x_n = y_n for every n: S_1 = |x' - y'| = 0 (all permutation keys equal, the
"permutation" is the tie order of qsort) and S_2 = 0 (keystream of zeros).
Each happens for 1 hash in 125; both together for 1 in 15 625.

This script changes one pixel of an image until both happen, encrypts it with
the reference and board models and plots plain image, cipher and keystream.

    python3 analysis/collapse_demo.py [image]        # default: plane
"""
import hashlib
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import cryptolmap as cl  # noqa: E402

RESULTS = cl.SIM_ROOT / "results"
BUILD = cl.SIM_ROOT / "build" / "analysis"


def find(base: np.ndarray):
    tries = 0
    for pos in range(base.size):
        r, c = divmod(pos * 7919 % base.size, base.shape[1])     # spread over the image
        for dv in (1, 2, 3):
            im = base.copy()
            im[r, c] = (int(im[r, c]) + dv) % 256
            tries += 1
            d = hashlib.sha256(im.tobytes()).digest()
            if (1600 + sum(d[:16])) % 125 == 0 and (4800 + sum(d[16:])) % 125 == 0:
                return im, (r, c), tries
    raise RuntimeError("not found")


def main(name: str = "plane"):
    base = cl.load_image(name)
    im, (r, c), tries = find(base)
    ic = cl.initial_conditions(im)
    print(f"{cl.IMAGES[name]}: pixel ({r},{c}) {base[r, c]} -> {im[r, c]} (candidate {tries}); "
          f"x0' = {ic['x0_perm']} , x0'' = {ic['x0_diff']}")
    BUILD.mkdir(parents=True, exist_ok=True)
    ref = cl.ReferenceModel(BUILD / "reference").encrypt(im)
    brd = cl.BoardModel(BUILD / "board").encrypt(im)
    lines = []
    for label, e in (("reference", ref), ("board", brd)):
        same = int((e["cipher"] == im).sum())
        line = (f"{label:9s}: keystream bytes equal to 0: {int((e['keystream'] == 0).sum())} / {im.size}, "
                f"cipher pixels equal to the plain image: {same} / {im.size}, "
                f"cipher entropy {cl.entropy(e['cipher']):.4f} (plain {cl.entropy(im):.4f})")
        print(line)
        lines.append(line)

    fig, ax = plt.subplots(1, 3, figsize=(10, 3.6))
    for a, img, t in [(ax[0], im, f"plain ({cl.IMAGES[name]}, pixel ({r},{c}) +{int(im[r, c]) - int(base[r, c])})"),
                      (ax[1], brd["cipher"], "cipher image (board-exact model)"),
                      (ax[2], brd["keystream"], "keystream (all zeros)")]:
        a.imshow(img, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
        a.set_title(t, fontsize=9)
        a.set_xticks([]); a.set_yticks([])
    fig.suptitle(f"x0' = {ic['x0_perm']} = {int(ic['x0_perm'] * 128)}/128,  "
                 f"x0'' = {ic['x0_diff']} = {int(ic['x0_diff'] * 128)}/128", fontsize=10)
    fig.tight_layout()
    (RESULTS / "figures").mkdir(parents=True, exist_ok=True)
    fig.savefig(RESULTS / "figures" / f"collapse_{name}.png", dpi=110)
    (RESULTS / f"collapse_{name}.txt").write_text(
        f"{cl.IMAGES[name]}: pixel ({r},{c}) {base[r, c]} -> {im[r, c]}; x0' = {ic['x0_perm']}, x0'' = {ic['x0_diff']}\n"
        + "\n".join(lines) + "\n")
    print(f"-> results/figures/collapse_{name}.png, results/collapse_{name}.txt")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "plane")
