#!/usr/bin/env python3
"""Reproduce the image-encryption statistics of the manuscript for

  reference  gcc / double-precision implementation of the manuscript
             (common/main.cpp)
  board      bit-exact model of the HW/SW board (board_exact/)

and write tables, raw results and figures to results/.

    python3 analysis/run_all.py                    # everything (~15 min on 24 cores)
    python3 analysis/run_all.py --models board --runs 20 --skip-nist

Every random choice is seeded, so two runs give identical results.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

import cryptolmap as cl
import nist_sts

RESULTS = cl.SIM_ROOT / "results"
BUILD = cl.SIM_ROOT / "build" / "analysis"

# manuscript values (Tables of correlation/entropy, NPCR/UACI/key sensitivity)
PAPER = {
    "corr_entropy": {  # (H, V, D, entropy) plain, cipher
        "plane": ((0.9663, 0.9641, 0.9370, 6.7059), (-0.0020, 0.0019, 0.0002, 7.9993)),
        "baboon": ((0.8665, 0.7587, 0.7261, 7.1391), (0.0014, -0.0021, 0.0011, 7.9994)),
        "couple": ((0.9466, 0.9531, 0.9119, 7.0581), (0.0020, 0.0009, 0.0001, 7.9992)),
        "gray": ((0.9965, 0.9998, 0.9964, 4.3923), (-0.0010, 0.0008, 0.0016, 7.9993)),
        "lake": ((0.9751, 0.9715, 0.9578, 7.4845), (-0.0011, -0.0008, 0.0000, 7.9994)),
        "tank": ((0.8862, 0.8778, 0.8392, 5.9916), (-0.0008, -0.0019, -0.0006, 7.9993)),
    },
    "npcr_uaci_diff": {  # NPCR, UACI, Diff(x0''-1e-14), Diff(x0''+1e-14)
        "plane": (99.61, 33.45, 99.62, 99.63),
        "baboon": (99.61, 33.45, 99.61, 99.61),
        "couple": (99.60, 33.39, 99.62, 99.58),
        "gray": (99.61, 33.47, 99.61, 99.62),
        "lake": (99.61, 33.43, 99.62, 99.58),
        "tank": (99.61, 33.47, 99.60, 99.61),
    },
}


# ---------------------------------------------------------------------------
# workers (top level so that they can run in a process pool)
# ---------------------------------------------------------------------------

def _model(name: str):
    if name == "reference":
        return cl.ReferenceModel(BUILD / name)
    return cl.BoardModel(BUILD / "board")


def _encrypt(model_name: str, img: np.ndarray, pl: str = "model", image_name: str | None = None,
             **kw) -> dict:
    """pl only matters for the board: 'cosim' exists for the benchmark images only,
    perturbed images (NPCR/UACI, key sensitivity) always use the PL model."""
    m = _model(model_name)
    if model_name == "board":
        return m.encrypt(img, pl=pl, name=image_name, **kw)
    return m.encrypt(img, **kw)


def job_base(model_name, pl, image):
    img = cl.load_image(image)
    r = _encrypt(model_name, img, pl=pl, image_name=image)
    rec = cl.decrypt(r["cipher"], r["keystream"], r["position"])
    out = {
        "image": image,
        "plain": r["plain"], "permuted": r["permuted"], "cipher": r["cipher"],
        "keystream": r["keystream"], "position": r["position"],
        "roundtrip_ok": bool(np.array_equal(rec, img)),
    }
    if model_name == "board":
        out["s1"] = r["s1"]
        out["m_perm"] = r["m_perm"]
    return out


def job_npcr(model_name, image, run, row, col, base_cipher):
    img = cl.load_image(image).copy()
    img[row, col] = (int(img[row, col]) + 1) % 256
    r = _encrypt(model_name, img)
    s = cl.npcr_uaci(base_cipher, r["cipher"])
    ic = cl.initial_conditions(img)
    out = {"image": image, "run": run, "row": row, "col": col, **s,
           "x0_perm_dyadic": ic["x0_perm_dyadic"], "x0_diff_dyadic": ic["x0_diff_dyadic"],
           "keystream_zero_pct": 100 * float((r["keystream"] == 0).mean())}
    if model_name == "board":
        out["s1_tied_values"] = int(r["s1"].size - np.unique(r["s1"]).size)
    return out


def job_keysens(model_name, image, delta, base_cipher):
    img = cl.load_image(image)
    if model_name != "board":
        r = _encrypt(model_name, img, diff_ic_delta=delta)
        info = ""
    else:
        r = _encrypt(model_name, img, diff_delta=delta)
        info = r["pl_log"].splitlines()[0] if r["pl_log"] else ""
    return {"image": image, "delta": delta, "diff": cl.diff_rate(base_cipher, r["cipher"]),
            "cipher": r["cipher"], "info": info}


def job_cosim_check(image):
    """Encrypt with the stored RTL co-simulation keystream and with the PL model."""
    img = cl.load_image(image)
    a = _encrypt("board", img, pl="cosim", image_name=image)
    b = _encrypt("board", img, pl="model", image_name=image)
    return {"image": image,
            "keystream_mismatches": int((a["keystream"] != b["keystream"]).sum()),
            "cipher_mismatches": int((a["cipher"] != b["cipher"]).sum()),
            "m_perm_cosim": a["m_perm"], "m_perm_model": b["m_perm"]}


def job_nist(bits_key, bits):
    return bits_key, nist_sts.run(bits)


# ---------------------------------------------------------------------------

def write_csv(path: Path, rows: list[dict], fields: list[str] | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fields or list(rows[0].keys())
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6f}" if isinstance(v, float) else v) for k, v in r.items()})


def save_png(path: Path, img: np.ndarray):
    from PIL import Image
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(img.astype(np.uint8)).save(path)


def run_model(model_name: str, args, pool: ProcessPoolExecutor) -> dict:
    out_dir = RESULTS / model_name
    out_dir.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(out_dir / "images", ignore_errors=True)   # no image of a previous run survives
    save_images = True
    pl = args.pl
    t0 = time.time()
    print(f"== {model_name}: preparing")
    m = _model(model_name)
    if model_name != "board":
        m.prepare(["0.0", "(-POW(10,-14))", "(+POW(10,-14))"])
    else:
        m.prepare()

    summary: dict = {"model": model_name, "pl": pl if model_name == "board" else None}

    # 1. encryption of the benchmark images, entropy, correlation, histogram
    print(f"== {model_name}: encrypting benchmark images")
    base = {r["image"]: r for r in pool.map(job_base, [model_name] * len(args.images),
                                            [pl] * len(args.images), args.images)}
    rows = []
    for name in args.images:
        r = base[name]
        cp, cc = cl.correlation(r["plain"]), cl.correlation(r["cipher"])
        per, start = cl.eventual_period(r["keystream"].reshape(-1))
        row = {
            "image": name, "paper_name": cl.IMAGES[name], "roundtrip_ok": r["roundtrip_ok"],
            "plain_H": cp["H"], "plain_V": cp["V"], "plain_D": cp["D"],
            "plain_entropy": cl.entropy(r["plain"]),
            "cipher_H": cc["H"], "cipher_V": cc["V"], "cipher_D": cc["D"],
            "cipher_entropy": cl.entropy(r["cipher"]),
            "cipher_chi2": cl.chi2_uniform(r["cipher"]),
            "keystream_entropy": cl.entropy(r["keystream"]),
            "keystream_max": int(r["keystream"].max()),
            "keystream_msb_set_pct": 100 * float((r["keystream"] >= 128).mean()),
            "keystream_distinct_32B_blocks": int(np.unique(r["keystream"].reshape(-1, 32), axis=0).shape[0]),
            "keystream_period": per if per else "", "keystream_period_start": start if per is not None else "",
        }
        if model_name == "board":
            s1 = r["s1"]
            u, c = np.unique(s1, return_counts=True)
            sp, ss = cl.eventual_period(s1)
            row.update({"m_perm": r["m_perm"], "s1_distinct": int(u.size),
                        "s1_values_in_ties": int(c[c > 1].sum()),
                        "s1_period": sp if sp else "", "s1_period_start": ss if sp is not None else ""})
        rows.append(row)
        for k in ("permuted", "cipher", "keystream") if save_images else ():
            save_png(out_dir / "images" / f"{name}_{k}.png", r[k])
        np.save(BUILD / f"{model_name}_{name}_base.npy",
                np.stack([r["plain"], r["permuted"], r["cipher"], r["keystream"]]))
        np.save(BUILD / f"{model_name}_{name}_position.npy", r["position"])
        if model_name == "board":
            np.save(BUILD / f"{model_name}_{name}_s1.npy", r["s1"])
    write_csv(out_dir / "metrics.csv", rows)
    summary["metrics"] = rows

    # 2. board model vs stored RTL co-simulation
    if model_name == "board":
        cos = [n for n in args.images
               if (cl.SIM_ROOT.parent / "cryptolmap_hls" / "results" / "cosim" / n / "keystream.bin").exists()]
        if cos:
            print(f"== board: checking PL model against RTL co-simulation ({len(cos)} images)")
            chk = list(pool.map(job_cosim_check, cos))
            write_csv(out_dir / "cosim_check.csv", chk)
            summary["cosim_check"] = chk

    # 3. differential attack: NPCR / UACI over random single-pixel changes
    rng = np.random.default_rng(args.seed)
    print(f"== {model_name}: NPCR/UACI, {args.runs} runs per image")
    tasks = []
    for name in args.images:
        for run in range(args.runs):
            row, col = (int(v) for v in rng.integers(0, cl.H, 2))
            tasks.append((model_name, name, run, row, col, base[name]["cipher"]))
    npcr_rows = list(pool.map(job_npcr, *zip(*tasks), chunksize=4)) if tasks else []
    if npcr_rows:
        write_csv(out_dir / "npcr_uaci_runs.csv", npcr_rows)
    agg = []
    crit = cl.npcr_uaci_critical(0.05)
    for name in args.images:
        rr = [r for r in npcr_rows if r["image"] == name]
        if not rr:
            continue
        n, u = np.array([r["npcr"] for r in rr]), np.array([r["uaci"] for r in rr])
        agg.append({"image": name, "runs": len(rr), "npcr_mean": n.mean(), "npcr_min": n.min(),
                    "npcr_max": n.max(), "uaci_mean": u.mean(), "uaci_min": u.min(), "uaci_max": u.max(),
                    "npcr_pass_rate": float((n >= crit["npcr_min"]).mean()),
                    "uaci_pass_rate": float(((u >= crit["uaci_lo"]) & (u <= crit["uaci_hi"])).mean())})
    if agg:
        write_csv(out_dir / "npcr_uaci.csv", agg)
    summary["npcr_uaci"] = agg
    summary["npcr_uaci_critical_005"] = crit

    # 4. key sensitivity on the diffusion initial condition x0''
    print(f"== {model_name}: key sensitivity")
    # x0'' -/+ 1e-14 as in the manuscript (glibc pow(10,-14) == 1e-14)
    deltas = ["(-POW(10,-14))", "(+POW(10,-14))"] if model_name != "board" else ["-1e-14", "1e-14"]
    ks_tasks = [(model_name, n, d, base[n]["cipher"]) for n in args.images for d in deltas]
    ks = list(pool.map(job_keysens, *zip(*ks_tasks)))
    for r in ks:
        if r["image"] == "plane" and save_images:
            tag = "minus" if r["delta"].lstrip("(").startswith("-") else "plus"
            save_png(out_dir / "images" / f"plane_cipher_keysens_{tag}.png", r["cipher"])
            save_png(out_dir / "images" / f"plane_cipher_keysens_{tag}_difference.png",
                     np.where(r["cipher"] != base["plane"]["cipher"], 255, 0))
    for r in ks:
        r.pop("cipher")
    write_csv(out_dir / "key_sensitivity.csv", ks)
    summary["key_sensitivity"] = ks

    # 5. noise and information loss (Airplane, as in the manuscript)
    if "plane" in args.images:
        print(f"== {model_name}: noise and information loss")
        b = base["plane"]
        nrng = np.random.default_rng(args.seed + 1)
        cases = [("salt_pepper_0.125", lambda c: cl.salt_pepper(c, 0.125, nrng)),
                 ("salt_pepper_0.25", lambda c: cl.salt_pepper(c, 0.25, nrng)),
                 ("salt_pepper_0.5", lambda c: cl.salt_pepper(c, 0.5, nrng)),
                 ("gaussian_0.001", lambda c: cl.gaussian(c, 0.001, nrng)),
                 ("gaussian_0.01", lambda c: cl.gaussian(c, 0.01, nrng)),
                 ("gaussian_0.1", lambda c: cl.gaussian(c, 0.1, nrng))]

        def crop_center(c):
            c = c.copy(); c[127:383, 127:383] = 0; return c

        def crop_half(c):
            c = c.copy(); c[:, :256] = 0; return c
        cases += [("loss_256x256", crop_center), ("loss_512x256", crop_half)]
        nl = []
        for tag, f in cases:
            damaged = f(b["cipher"])
            rec = cl.decrypt(damaged, b["keystream"], b["position"])
            if save_images:
                save_png(out_dir / "images" / f"plane_{tag}_decrypted.png", rec)
            nl.append({"case": tag, "psnr_db": cl.psnr(rec, b["plain"]),
                       "pixels_correct_pct": 100 * float((rec == b["plain"]).mean())})
        write_csv(out_dir / "noise_loss.csv", nl)
        summary["noise_loss"] = nl

    # 6. NIST SP 800-22 on keystreams
    if not args.skip_nist and nist_sts.available():
        print(f"== {model_name}: NIST SP 800-22")
        keys, bits = [], []
        for n in args.images:
            for order in (["byte", "bitplane"] if n == "plane" else ["byte"]):
                keys.append(f"{n}_{order}")
                bits.append(cl.bits_of(base[n]["keystream"], order))
        nist = dict(pool.map(job_nist, keys, bits))
        (out_dir / "nist.json").write_text(json.dumps(nist, indent=1))
        tab = []
        for k, res in nist.items():
            s = nist_sts.summary(res)
            row = {"sequence": k, "pvalues_pass": f"{s['n_pass']}/{s['n_pvalues']}",
                   "tests_failed": " ".join(s["tests_failed"]),
                   "not_applicable": " ".join(s["tests_not_applicable"])}
            for (label, p) in nist_sts.paper_rows(res):
                row[label] = "n/a" if p is None else f"{p:.6f}"
            tab.append(row)
        write_csv(out_dir / "nist.csv", tab)
        summary["nist"] = tab
    elif not args.skip_nist:
        print("   NIST STS not built: run analysis/get_sts.sh (skipping)")

    summary["elapsed_s"] = round(time.time() - t0, 1)
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    print(f"== {model_name}: done in {summary['elapsed_s']} s -> {out_dir}")
    return summary


def cross_check(images):
    """Board-exact model vs reference model, bit for bit: benchmark ciphers and
    their intermediate values, every NPCR/UACI run and every key-sensitivity run."""
    rows = []
    def runs(m, f, key):
        p = RESULTS / m / f
        if not p.exists():
            return None
        with open(p) as fh:
            return [r[key] for r in csv.DictReader(fh)]
    for n in images:
        a = BUILD / f"reference_{n}_base.npy"
        b = BUILD / f"board_{n}_base.npy"
        if not (a.exists() and b.exists()):
            continue
        A, B = np.load(a), np.load(b)
        pa, pb = np.load(BUILD / f"reference_{n}_position.npy"), np.load(BUILD / f"board_{n}_position.npy")
        rows.append({"image": n,
                     "keystream_identical": bool(np.array_equal(A[3], B[3])),
                     "permutation_identical": bool(np.array_equal(pa, pb)),
                     "cipher_identical": bool(np.array_equal(A[2], B[2]))})
    if not rows:
        return
    na, nb = runs("reference", "npcr_uaci_runs.csv", "npcr"), runs("board", "npcr_uaci_runs.csv", "npcr")
    ua, ub = runs("reference", "npcr_uaci_runs.csv", "uaci"), runs("board", "npcr_uaci_runs.csv", "uaci")
    ties = runs("board", "npcr_uaci_runs.csv", "s1_tied_values")
    ka, kb = runs("reference", "key_sensitivity.csv", "diff"), runs("board", "key_sensitivity.csv", "diff")
    if na is not None and nb is not None:
        same = [x == y and u == v for x, y, u, v in zip(na, nb, ua, ub)]
        diff_with_ties = sum(1 for s, t in zip(same, ties) if not s and int(t) > 0)
        rows.append({"image": f"NPCR/UACI runs ({len(same)})", "keystream_identical": "",
                     "permutation_identical": "",
                     "cipher_identical": f"{sum(same)} identical; {len(same) - sum(same)} differ, "
                                         f"{diff_with_ties} of them with tied S_1 values"})
    if ka is not None and kb is not None:
        rows.append({"image": f"key-sensitivity runs ({len(ka)})", "keystream_identical": "",
                     "permutation_identical": "",
                     "cipher_identical": f"{sum(x == y for x, y in zip(ka, kb))} identical Diff values"})
    write_csv(RESULTS / "board_vs_reference.csv", rows)
    print("== board vs reference (bit for bit):")
    for r in rows:
        print("   ", r)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--models", nargs="+", default=["reference", "board"],
                    choices=["reference", "board"],
                    help="reference = gcc/double model of the manuscript, board = bit-exact board model")
    ap.add_argument("--images", nargs="+", default=list(cl.IMAGES))
    ap.add_argument("--runs", type=int, default=100, help="NPCR/UACI runs per image (default 100, as Differential_analysis/main.m)")
    ap.add_argument("--pl", default="model", choices=["model", "cosim"],
                    help="board PL stage: C-simulation model (default) or stored RTL co-simulation outputs "
                         "(benchmark images only, so NPCR/UACI and key sensitivity always use the model)")
    ap.add_argument("--seed", type=int, default=2024)
    ap.add_argument("--jobs", type=int, default=cl.cpu_count())
    ap.add_argument("--skip-nist", action="store_true")
    args = ap.parse_args()

    BUILD.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(args.jobs) as pool:
        for m in args.models:
            run_model(m, args, pool)
    cross_check(args.images)
    import collapse_demo
    collapse_demo.main()
    if "reference" in args.models and "board" in args.models:
        import save_reference_ciphers
        save_reference_ciphers.main([])
    import figures
    figures.make_all()   # reference vs board, from the results on disk
    import make_tables
    make_tables.main()


if __name__ == "__main__":
    main()
