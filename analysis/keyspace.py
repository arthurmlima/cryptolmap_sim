#!/usr/bin/env python3
"""Key space (Section 4.2.2) and plaintext attacks (Sections 4.2.7, 4.2.8),
checked on the algorithm and on the implementation.

    python3 analysis/keyspace.py [--jobs N]

x0' = c1 + hash_1 and x0'' = c2 + hash_2, hash = S/16000 where S is the sum of
16 bytes of the SHA-256 of the image (0 <= S <= 4080). The manuscript takes the
offsets c1, c2 as the secret key (2^53 each); its experiments, the FPGA kernel
(cryptolmap_hls/src/sub_modules.cpp, set_hash_stream) and this repository use
c1 = 0.1, c2 = 0.3.

  1. Table 3: SHA-256 of the six images vs the manuscript.
  2. Distribution of S: number of values, collision probability, entropy.
  3. Key sensitivity at the precision limit: x0' and x0'' changed by 1 ulp
     (reference model, PERM_IC_DELTA / DIFF_IC_DELTA), Diff of Eq. (22).
     Share of initial conditions whose orbit is the same as the one of the
     neighbouring double after the first iteration (equivalent keys).
  4. One-pixel change that keeps S1 and S2: search over single-pixel changes
     of Airplane; NPCR/UACI of the pair.
  5. Chosen plaintext: a constant image gives the keystream of its S2
     directly (the permutation does not change a constant image); applied to
     an Airplane variant with the same S2.
  6. Cipher-only recovery with c1 = 0.1, c2 = 0.3 (as implemented): the 4081
     keystreams are tried on the Airplane cipher (the right one leaves the
     permuted plain image, whose histogram is the plain histogram), then the
     4081 permutations until the SHA-256 of the result gives back S1, S2.

Writes results/keyspace.json and results/figures/keyspace_*.png.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import cryptolmap as cl  # noqa: E402

RESULTS = cl.SIM_ROOT / "results"
FIG = RESULTS / "figures"
BUILD = cl.SIM_ROOT / "build" / "analysis"
N = 512 * 512
C1, C2 = 0.1, 0.3
MU1, MU2, DT = 128.0, 256.0, 10

PAPER_TABLE3 = {
    "plane": "DB EE 6B AC F0 D0 80 04 30 AB 46 C6 93 48 1B A5 A5 74 17 C2 A4 97 B0 6F 3D 35 37 84 ED 41 B5 DF",
    "baboon": "EC 56 F8 95 30 4C FF 5C 01 53 EF CF E5 17 A0 4F CB 7E DF FE 7F 9C FA 82 07 B4 B9 49 CF 57 16 8F",
    "couple": "55 87 CF 06 FE 0F 7D 2A E0 79 E4 B1 14 B5 69 86 D4 E5 57 1D F2 92 81 FA 14 19 F1 91 D6 07 32 C7",
    "gray": "3B B5 58 48 AD 71 12 2C F9 3C 3F 4F 4C 0C E8 6B 7A 1A AD 07 F9 3D 0F 39 62 6E 81 32 80 9A 08 A8",
    "lake": "C8 96 39 A0 C3 11 1B 76 A6 2F 47 DB 6E 7B 2E 9D 93 15 06 CE 2E 28 06 13 96 03 D9 4F 99 7A AD 69",
    "tank": "AC 24 C7 97 CE D5 CB 19 E6 76 D4 6D 43 8D BA D1 0A 3F 3A 3D 3F 8E 0D 95 27 60 60 71 BC 1F 36 AA",
}


def sums(buf: bytes) -> tuple[int, int]:
    d = hashlib.sha256(buf).digest()
    return sum(d[:16]), sum(d[16:])


def ic(s: int, c: float) -> float:
    return s / (16.0 * 1000.0) + c


def sum_distribution() -> np.ndarray:
    p = np.ones(256) / 256
    d = p
    for _ in range(15):
        d = np.convolve(d, p)
    return d  # P(S = s), s = 0..4080


# ------------------------------------------------------------ chaotic maps (bit-exact with the C code)
def _step(mu, x, y):
    l1 = mu * x * (1.0 - x)
    l2 = mu * y - mu * (y * y)
    return np.modf(l1)[0], np.modf(l2)[0]


def keystreams(x0: np.ndarray) -> np.ndarray:
    """Keystream of the FPGA kernel (logmap, sub_modules.cpp) for every x0'' -> uint8 [N, len(x0)]."""
    x = np.array(x0, dtype=np.float64)
    y = x.copy()
    for _ in range(DT):
        x, y = _step(MU2, x, y)
    out = np.empty((N, x.size), np.uint8)
    for i in range(N):
        x, y = _step(MU2, x, y)
        out[i] = (np.abs(x - y) * 100000.0).astype(np.int64) % 256
    return out


def perm_sequences(x0: np.ndarray) -> np.ndarray:
    """S1 of logmap_perm (sw/appcpp/src/encrypto.cpp) for every x0' -> float64 [N, len(x0)]."""
    x = np.array(x0, dtype=np.float64)
    y = x.copy()
    for _ in range(DT):
        x, y = _step(MU1, x, y)
    out = np.empty((N, x.size))
    for i in range(N):
        x, y = _step(MU1, x, y)
        out[i] = np.abs(x - y)
    return out


def order_of(s1: np.ndarray) -> np.ndarray:
    """Pixel taken by each position of the permuted image (descending sort, as cmp())."""
    return np.argsort(-s1, kind="stable")


def entropy_rows(img_cols: np.ndarray) -> np.ndarray:
    ent = np.empty(img_cols.shape[0])
    for i, row in enumerate(img_cols):
        p = np.bincount(row, minlength=256) / row.size
        p = p[p > 0]
        ent[i] = -(p * np.log2(p)).sum()
    return ent


# ------------------------------------------------------------ reference model with extra defines
class RefDefines(cl.ReferenceModel):
    def __init__(self, build_dir, perm_delta="0.0", diff_delta="0.0"):
        super().__init__(build_dir)
        self.defines = [f"-DPERM_IC_DELTA={perm_delta}", f"-DDIFF_IC_DELTA={diff_delta}"]
        self.tag = "".join(c if c.isalnum() else {"-": "m", "+": "p", ".": "d"}.get(c, "_")
                           for c in f"p{perm_delta}_d{diff_delta}")

    def _exe(self, diff_ic_delta):
        import subprocess
        exe = self.build_dir / f"keyspace_{self.tag}"
        if not exe.exists():
            subprocess.run([str(cl.SIM_ROOT / "common" / "build_reference.sh"), str(exe), str(self.build_dir),
                            *self.defines], check=True, capture_output=True)
        return exe


# ------------------------------------------------------------ parallel single-pixel search
_IMG = None


def _init(img_bytes):
    global _IMG
    _IMG = bytearray(img_bytes)


def _search(args):
    pixels, target1, target2, need_both = args
    buf = _IMG
    tried = m1 = m2 = 0
    for p in pixels:
        orig = buf[p]
        for v in range(256):
            if v == orig:
                continue
            buf[p] = v
            s1, s2 = sums(bytes(buf))
            tried += 1
            m1 += s1 == target1
            m2 += s2 == target2
            if s2 == target2 and (s1 == target1 or not need_both):
                buf[p] = orig
                return {"pixel": int(p), "value": v, "tried": tried, "s1_hits": m1, "s2_hits": m2}
        buf[p] = orig
    return {"pixel": None, "tried": tried, "s1_hits": m1, "s2_hits": m2}


def single_pixel_search(img: np.ndarray, target1, target2, need_both, jobs, seed):
    order = np.random.default_rng(seed).permutation(N)
    chunks = [(order[i:i + 64], target1, target2, need_both) for i in range(0, N, 64)]
    tot = {"tried": 0, "s1_hits": 0, "s2_hits": 0}
    t0 = time.time()
    with mp.get_context("fork").Pool(jobs, initializer=_init, initargs=(img.tobytes(),)) as pool:
        for r in pool.imap_unordered(_search, chunks):
            for k in tot:
                tot[k] += r[k]
            if r["pixel"] is not None:
                pool.terminate()
                return dict(tot, pixel=r["pixel"], value=r["value"], seconds=time.time() - t0)
    return dict(tot, pixel=None, seconds=time.time() - t0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--jobs", type=int, default=cl.cpu_count())
    ap.add_argument("--seed", type=int, default=2024)
    a = ap.parse_args()
    FIG.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    out = {}
    ref = cl.ReferenceModel(BUILD)
    imgs = {k: cl.load_image(k).astype(np.uint8) for k in cl.IMAGES}

    # 1. Table 3
    out["table3"] = {}
    for k, img in imgs.items():
        h = hashlib.sha256(img.tobytes()).hexdigest().upper()
        paper = PAPER_TABLE3[k].replace(" ", "")
        s1, s2 = sums(img.tobytes())
        out["table3"][k] = {"sha256": h, "equals_paper": h == paper, "S1": s1, "S2": s2,
                            "x0_perm": ic(s1, C1), "x0_diff": ic(s2, C2)}
    print("Table 3:", {k: v["equals_paper"] for k, v in out["table3"].items()})

    # 2. distribution of S
    p = sum_distribution()
    out["sum_distribution"] = {"values": int(p.size), "collision_probability": float((p * p).sum()),
                               "one_in": float(1 / (p * p).sum()),
                               "entropy_bits": float(-(p[p > 0] * np.log2(p[p > 0])).sum()),
                               "std": float(np.sqrt(16 * (256 ** 2 - 1) / 12))}
    print("S distribution:", out["sum_distribution"])

    # 3. 1-ulp key sensitivity
    out["ulp_sensitivity"] = {}
    for k, img in imgs.items():
        base = ref.encrypt(img)["cipher"]
        t3 = out["table3"][k]
        row = {}
        for which, x0 in (("x0_perm", t3["x0_perm"]), ("x0_diff", t3["x0_diff"])):
            for sign in ("-", "+"):
                ulp = float(np.spacing(x0)) if sign == "+" else float(x0 - np.nextafter(x0, 0))
                delta = f"({sign}{ulp!r})"
                model = RefDefines(BUILD, perm_delta=delta if which == "x0_perm" else "0.0",
                                   diff_delta=delta if which == "x0_diff" else "0.0")
                c = model.encrypt(img)["cipher"]
                row[f"{which}{sign}1ulp"] = {"delta": ulp, "diff_pct": cl.diff_rate(base, c)}
        out["ulp_sensitivity"][k] = row
        print("1 ulp:", k, {kk: round(v["diff_pct"], 3) for kk, v in row.items()})

    rng = np.random.default_rng(a.seed)
    out["ulp_merge"] = {}
    for mu, c, name in ((MU1, C1, "x0_perm"), (MU2, C2, "x0_diff")):
        x0 = ic(rng.integers(0, 4081, 200000), c)
        a1 = _step(mu, x0, x0)
        for sign, nb in (("-", np.nextafter(x0, 0)), ("+", np.nextafter(x0, 2))):
            b1 = _step(mu, nb, nb)
            out["ulp_merge"][f"{name}{sign}1ulp"] = float(((a1[0] == b1[0]) & (a1[1] == b1[1])).mean())
    print("orbits merged after one iteration:", out["ulp_merge"])

    # 4. one-pixel change keeping S1 and S2
    plane = imgs["plane"]
    s1, s2 = sums(plane.tobytes())
    r = single_pixel_search(plane, s1, s2, True, a.jobs, a.seed)
    out["same_hash_sums_pair"] = r
    print("one-pixel pair search:", r)
    if r["pixel"] is not None:
        var = plane.copy().ravel()
        var[r["pixel"]] = r["value"]
        var = var.reshape(plane.shape)
        e0, e1 = ref.encrypt(plane), ref.encrypt(var)
        nu = cl.npcr_uaci(e0["cipher"], e1["cipher"])
        out["same_hash_sums_pair"].update(
            row=int(r["pixel"] // 512), col=int(r["pixel"] % 512), old=int(plane.ravel()[r["pixel"]]),
            sha256_differs=hashlib.sha256(plane.tobytes()).digest() != hashlib.sha256(var.tobytes()).digest(),
            keystream_identical=bool((e0["keystream"] == e1["keystream"]).all()),
            permutation_identical=bool((e0["position"] == e1["position"]).all()),
            cipher_pixels_different=int((e0["cipher"] != e1["cipher"]).sum()), **nu)
        print("  NPCR/UACI of the pair:", nu)

    # 5. chosen plaintext: constant image
    best = max(range(256), key=lambda v: p[sums(np.full(N, v, np.uint8).tobytes())[1]])
    const = np.full((512, 512), best, np.uint8)
    cs1, cs2 = sums(const.tobytes())
    ec = ref.encrypt(const)
    k0 = ec["cipher"] ^ np.uint8(best)
    r5 = single_pixel_search(plane, None, cs2, False, a.jobs, a.seed + 1)
    var = plane.copy().ravel()
    var[r5["pixel"]] = r5["value"]
    var = var.reshape(plane.shape)
    ev = ref.encrypt(var)
    stripped = ev["cipher"] ^ k0
    out["chosen_plaintext"] = {
        "constant_value": best, "constant_S2": cs2,
        "keystream_recovered_exactly": bool((k0 == ec["keystream"]).all()),
        "variant_pixel": r5["pixel"], "variant_value": r5["value"], "variant_search_tried": r5["tried"],
        "stripped_equals_permuted_variant": bool((stripped == ev["permuted"]).all()),
        "entropy_cipher": cl.entropy(ev["cipher"]), "entropy_stripped": cl.entropy(stripped),
        "entropy_plain": cl.entropy(var)}
    print("chosen plaintext:", out["chosen_plaintext"])

    # 6. cipher-only recovery with the implemented offsets
    cipher = ref.encrypt(plane)["cipher"].ravel()
    t0 = time.time()
    s_all = np.arange(4081)
    ks = keystreams(ic(s_all, C2))                                   # [N, 4081]
    t_ks = time.time() - t0
    true_s1, true_s2 = s1, s2
    check_ks = bool((ks[:, true_s2] == np.fromfile(cl.SIM_ROOT / "reference_ciphers" / "plane" / "keystream.bin",
                                                   np.uint8)).all())
    ent = entropy_rows(np.ascontiguousarray((ks ^ cipher[:, None]).T))
    del ks
    s2_found = int(np.argmin(ent))
    q = cipher ^ keystreams(np.array([ic(s2_found, C2)]))[:, 0]
    t_s2 = time.time() - t0
    order_s1 = np.argsort(-p, kind="stable")                         # most probable sums first
    found, tried = None, 0
    for start in range(0, 4081, 128):
        cand = order_s1[start:start + 128]
        seqs = perm_sequences(ic(cand, C1))
        for j, s in enumerate(cand):
            tried += 1
            plain = np.empty(N, np.uint8)
            plain[order_of(seqs[:, j])] = q
            if sums(plain.tobytes()) == (int(s), s2_found):
                found = (int(s), plain)
                break
        del seqs
        if found:
            break
    t_all = time.time() - t0
    out["cipher_only_recovery"] = {
        "numpy_keystream_equals_rtl": check_ks, "keystream_candidates": 4081,
        "s2_found": s2_found, "s2_true": true_s2, "entropy_correct": float(ent[s2_found]),
        "entropy_other_min": float(np.min(np.delete(ent, s2_found))),
        "seconds_keystream_scan": t_s2, "s1_candidates_tried": tried,
        "s1_found": found[0] if found else None, "s1_true": true_s1,
        "recovered_equals_plain": bool(found and (found[1] == plane.ravel()).all()),
        "seconds_total": t_all, "seconds_generate_4081_keystreams": t_ks}
    print("cipher-only recovery:", out["cipher_only_recovery"])

    # figure
    fig, axs = plt.subplots(1, 4, figsize=(14, 3.6))
    axs[0].imshow(cipher.reshape(512, 512), cmap="gray", vmin=0, vmax=255); axs[0].set_title("(a) Airplane cipher", fontsize=9)
    axs[1].plot(ent, ",k"); axs[1].plot([s2_found], [ent[s2_found]], "or", ms=4)
    axs[1].set_title("(b) entropy of cipher XOR K(S2), 4081 candidates", fontsize=9)
    axs[1].set_xlabel("S2"); axs[1].set_ylabel("bits")
    axs[2].hist(q, bins=256, range=(0, 256), color="k"); axs[2].set_title(f"(c) histogram for S2 = {s2_found}", fontsize=9)
    if found:
        axs[3].imshow(found[1].reshape(512, 512), cmap="gray", vmin=0, vmax=255)
    axs[3].set_title(f"(d) recovered, S1 = {found[0] if found else '-'}", fontsize=9)
    for ax in (axs[0], axs[3]):
        ax.set_xticks([]); ax.set_yticks([])
    fig.tight_layout()
    fig.savefig(FIG / "keyspace_cipher_only.png", dpi=110)
    plt.close(fig)

    (RESULTS / "keyspace.json").write_text(json.dumps(out, indent=1, default=float))


if __name__ == "__main__":
    main()
