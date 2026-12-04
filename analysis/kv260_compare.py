#!/usr/bin/env python3
"""Cipher images computed by the KV260 board, compared with the simulation.

kv260_ciphers/<image>/ holds what the board computed, read from its memory
after each run (sw/run_jtag.tcl of the superproject with IMAGE_RAW and
DUMP_DIR):
    cipher.raw      cipher image, 512*512 bytes, row-major
    permuted.raw    permuted plain image, before the XOR
    keystream.bin   keystream sent by the FPGA to the ARM
    m_perm.txt      64-bit x0' register of the FPGA kernel
    jtag_uart.log   output of the program (x0', timing report, checksum)

This script writes cipher.png next to them and compares every image, byte for
byte, with:
    reference_ciphers/<image>/       reference simulation = board-exact model
    results/{reference,board}/images/<image>_{keystream,permuted,cipher}.png
                                     the images of the statistical tests
    cryptolmap_hls/results/cosim/    RTL co-simulation of the FPGA kernel
    --recompute                      the reference simulation (common/main.cpp)
                                     and the board-exact model, run now
It also checks the checksum printed by the board against the dumped cipher and
decrypts the board's cipher image. The program outputs of repeated runs,
kv260_ciphers/timing/<O0|O2>/<image>_run<k>.log, give the timing table.

    python3 analysis/kv260_compare.py [--recompute]

Output: kv260_ciphers/README.md, comparison.csv, timing/timing.csv, MANIFEST.sha256.
"""
import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import cryptolmap as cl

ROOT = cl.SIM_ROOT
KV = ROOT / "kv260_ciphers"
REF = ROOT / "reference_ciphers"
STATS = {"reference simulation": ROOT / "results" / "reference" / "images",
         "board-exact model": ROOT / "results" / "board" / "images"}
COSIM = ROOT.parent / "cryptolmap_hls" / "results" / "cosim"
BUILD = ROOT / "build" / "analysis" / "kv260"
N = cl.H * cl.W


def fnv1a32(b: bytes) -> str:
    h = 2166136261
    for x in b:
        h = ((h ^ x) * 16777619) & 0xFFFFFFFF
    return f"0x{h:08x}"


def same(a, b) -> int:
    """number of equal bytes"""
    return int(np.count_nonzero(np.asarray(a, np.uint8).reshape(-1) == np.asarray(b, np.uint8).reshape(-1)))


def png(p: Path) -> np.ndarray:
    return np.array(Image.open(p)).astype(np.uint8)


def compare(name: str, recompute: bool) -> dict:
    d, r = KV / name, REF / name
    info = json.loads((r / "info.json").read_text())
    brd = {k: np.fromfile(d / f, np.uint8) for k, f in
           [("cipher", "cipher.raw"), ("permuted", "permuted.raw"), ("keystream", "keystream.bin")]}
    assert all(v.size == N for v in brd.values()), name
    Image.fromarray(brd["cipher"].reshape(cl.H, cl.W)).save(d / "cipher.png")
    m_perm = (d / "m_perm.txt").read_text().split()[1]
    log = (d / "jtag_uart.log").read_text(errors="replace")
    printed = re.search(r"Cipher FNV-1a-32: (0x[0-9a-f]{8})", log).group(1)

    row = {"image": name, "manuscript_name": info["manuscript_name"],
           "m_perm_board": m_perm, "m_perm_simulation": info["m_perm_register"],
           "fnv_printed": printed, "fnv_dumped": fnv1a32(brd["cipher"].tobytes()),
           "fnv_simulation": info["cipher_fnv1a32"]}
    for k, f in [("keystream", "keystream.bin"), ("permuted", "permuted.raw"), ("cipher", "cipher.raw")]:
        row[f"{k}_eq_reference_ciphers"] = same(brd[k], np.fromfile(r / f, np.uint8))
        for label, sd in STATS.items():
            row[f"{k}_eq_stats_{label.split()[0]}"] = same(brd[k], png(sd / f"{name}_{k}.png"))
    rtl = COSIM / name
    if (rtl / "keystream.bin").exists():
        row["keystream_eq_rtl_cosim"] = same(brd["keystream"], np.fromfile(rtl / "keystream.bin", np.uint8))
        row["m_perm_rtl_cosim"] = (rtl / "m_perm.txt").read_text().split()[1]
    if recompute:
        img = cl.load_image(name)
        ref = cl.ReferenceModel(BUILD / "reference").encrypt(img)
        bx = cl.BoardModel(BUILD / "board").encrypt(img, name=name)
        for k in ("keystream", "permuted", "cipher"):
            row[f"{k}_eq_recomputed_reference"] = same(brd[k], ref[k])
            row[f"{k}_eq_recomputed_board_exact"] = same(brd[k], bx[k])
        row["m_perm_recomputed_board_exact"] = bx["m_perm"]
    plain = cl.load_image(name)
    pos = np.fromfile(r / "pixel_position.bin", "<i4").astype(np.int64)
    dec = cl.decrypt(brd["cipher"].reshape(cl.H, cl.W), brd["keystream"], pos)
    row["decrypts_to_plain"] = bool(np.array_equal(dec, plain))
    counts = [v for k, v in row.items() if "_eq_" in k]
    regs = [v for k, v in row.items() if k.startswith("m_perm_")]
    row["bit_exact"] = (all(c == N for c in counts) and len(set(regs)) == 1 and row["decrypts_to_plain"]
                        and len({printed, row["fnv_dumped"], row["fnv_simulation"]}) == 1)
    return row


def write_readme(rows, recompute):
    ok = lambda b: "yes" if b else "**NO**"
    eq = lambda row, keys: ok(all(row[k] == N for k in keys if k in row))
    L = ["# Cipher images computed by the KV260",
         "",
         "What the board computed for the six benchmark images, read from its memory after each run",
         "(superproject: `IMAGE_RAW=<image.raw> DUMP_DIR=<dir> xsdb sw/run_jtag.tcl`; Vivado/Vitis 2024.2",
         "build, application at `-O0`). Files of `<image>/`:",
         "",
         "| file | content |", "|---|---|",
         "| `cipher.raw`, `cipher.png` | cipher image, 512x512 bytes, row-major (PNG: lossless copy) |",
         "| `permuted.raw` | permuted plain image, before the XOR |",
         "| `keystream.bin` | keystream sent by the FPGA (low byte of each word of the DMA buffer) |",
         "| `m_perm.txt` | 64-bit x0' register of the FPGA kernel (AXI-Lite offset 0x20) |",
         "| `jtag_uart.log` | output of the program: x0', timing report, throughput, checksum |",
         "",
         "## Comparison with the simulation",
         "",
         "`python3 analysis/kv260_compare.py" + (" --recompute" if recompute else "") + "`. Every comparison is byte for byte"
         f" over the {N:,} bytes of an image.",
         "",
         "| image | x0' register (board = simulation) | keystream | permuted | cipher | images of the statistical tests"
         " | RTL co-simulation | simulation run now | board checksum | decrypts | bit-exact |",
         "|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in rows:
        stats = [k for k in row if "_eq_stats_" in k]
        recomp = [k for k in row if "_eq_recomputed_" in k]
        regs = {v for k, v in row.items() if k.startswith("m_perm_")}
        L.append(
            f"| {row['manuscript_name']} | `{row['m_perm_board']}` ({ok(len(regs) == 1)}) "
            f"| {eq(row, ['keystream_eq_reference_ciphers'])} | {eq(row, ['permuted_eq_reference_ciphers'])} "
            f"| {eq(row, ['cipher_eq_reference_ciphers'])} | {eq(row, stats)} "
            f"| {eq(row, ['keystream_eq_rtl_cosim']) if 'keystream_eq_rtl_cosim' in row else '-'} "
            f"| {eq(row, recomp) if recomp else 'not run'} "
            f"| `{row['fnv_printed']}` | {ok(row['decrypts_to_plain'])} | {ok(row['bit_exact'])} |")
    L += ["",
          "Columns:",
          "",
          "- *x0' register*: read from the FPGA kernel on the board; equal to `m_perm_register` of",
          "  `reference_ciphers/<image>/info.json`, to the board-exact model and to the RTL co-simulation.",
          "- *keystream, permuted, cipher*: equal to `reference_ciphers/<image>/` (written only where the reference",
          "  simulation and the board-exact model agree bit for bit).",
          "- *images of the statistical tests*: keystream, permuted and cipher images equal to",
          "  `results/reference/images` and `results/board/images`, from which `analysis/run_all.py` computes",
          "  Tables 4-6: the statistics of the paper's Section 4.2 hold for the board's cipher images as they are.",
          "- *RTL co-simulation*: keystream equal to `cryptolmap_hls/results/cosim/<image>/keystream.bin`.",
          "- *simulation run now*: keystream, permuted and cipher equal to a fresh run of the reference simulation",
          "  (`common/main.cpp`) and of the board-exact model.",
          "- *board checksum*: FNV-1a-32 printed by the program = that of `cipher.raw` = `cipher_fnv1a32` of the",
          "  reference.",
          "- *decrypts*: the board's cipher image, decrypted with the board's keystream and the permutation, gives the",
          "  plain image.",
          "",
          "Details per comparison (number of equal bytes): `comparison.csv`. Checksums of the files: `MANIFEST.sha256`.",
          ""]
    (KV / "README.md").write_text("\n".join(L))


# ---------------------------------------------------------------- timing
# kv260_ciphers/timing/<O0|O2>/<image>_run<k>.log: output of the program in
# repeated runs, application at -O0 (as built by sw/build_sw.sh) and at -O2
NUM = r"([0-9]+\.[0-9]+)"
FIELDS = {"tx": rf"Image transmission time: {NUM}", "hash": rf"Hash execution time: {NUM}",
          "sequence": rf"Sequence:\s+{NUM}", "diffusion": rf"All: {NUM}", "sort": rf"Sort:\s+{NUM}",
          "scramble": rf"Perm:\s+{NUM} sec\s+\*", "xor": rf"Bitxor time execution: {NUM}",
          "total": rf"Total time execution:\s+{NUM}", "mbps": rf"Throughput: {NUM}"}
PAPER_MS, PAPER_MBPS = 617.7, 3.395


def timing():
    rows = []
    for log in sorted((KV / "timing").glob("O*/*_run*.log")):
        text = log.read_text(errors="replace")
        v = {k: float(m.group(1)) for k, p in FIELDS.items() if (m := re.search(p, text))}
        if len(v) != len(FIELDS):          # output lost on the JTAG debug channel
            continue
        r = {"opt": log.parent.name, "image": log.name.split("_run")[0], "run": log.stem.split("_run")[1]}
        r.update({f"{k}_ms": round(x * 1e3, 3) for k, x in v.items() if k != "mbps"})
        r["x0_at_ms"] = round(r["tx_ms"] + r["hash_ms"], 3)
        r["mbps"] = v["mbps"]
        rows.append(r)
    if not rows:
        return None
    with open(KV / "timing" / "timing.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    med = lambda opt, img, k: float(np.median([r[k] for r in rows if r["opt"] == opt and r["image"] == img]))
    n = lambda opt, img: sum(r["opt"] == opt and r["image"] == img for r in rows)
    est = {r["image"]: r for r in csv.DictReader(open(ROOT / "results" / "throughput.csv"))}
    o2 = json.loads((ROOT / "results" / "timing_O2" / "plane" / "a53.json").read_text())["phases"]
    e = est["plane"]
    t_hash, t_pl = float(e["t_hash_ms"]), float(e["t_pl_ms"])
    o2_total = [t_hash + max(sum(o2[p][f"ms_{b}"] for p in ("1", "2", "3", "4")), t_pl - t_hash) + o2["5"][f"ms_{b}"]
                for b in ("fast", "slow")]
    L = ["## Timing on the board",
         "",
         "Medians of repeated runs (`timing/<O0|O2>/<image>_run<k>.log`, all values in `timing/timing.csv`), timer of",
         "`helloworld.cpp` (AXI Timer at 99.999 MHz), A53 at 1050 MHz. Estimate: `results/throughput.csv`",
         "(A53 timing model, fast-slow bounds) and the RTL co-simulation.",
         "",
         "| image | runs | diffusion map on the FPGA (co-simulation) | x0' at the ARM (co-simulation) | sort, Step 8 (estimate)"
         " | total at -O0 (estimate) | Mb/s at -O0 (estimate) | total at -O2 | Mb/s at -O2 |",
         "|---|---|---|---|---|---|---|---|---|"]
    for img in cl.IMAGES:
        e = est[img]
        L.append(
            f"| {cl.IMAGES[img]} | {n('O0', img)} + {n('O2', img)} "
            f"| {med('O0', img, 'diffusion_ms'):.3f} ms ({float(e['t_pl_ms']) - float(e['t_hash_ms']):.3f}) "
            f"| {med('O0', img, 'x0_at_ms'):.2f} ms ({float(e['t_hash_ms']):.2f}) "
            f"| {med('O0', img, 'sort_ms'):.1f} ms ({float(e['arm_sort_ms_fast']):.0f}-{float(e['arm_sort_ms_slow']):.0f}) "
            f"| {med('O0', img, 'total_ms'):.1f} ms ({float(e['total_ms_fast']):.0f}-{float(e['total_ms_slow']):.0f}) "
            f"| {med('O0', img, 'mbps'):.2f} ({float(e['mbps_slow']):.2f}-{float(e['mbps_fast']):.2f}) "
            f"| {med('O2', img, 'total_ms'):.1f} ms | {med('O2', img, 'mbps'):.2f} |")
    L += ["",
          f"Paper (Table 2): {PAPER_MS} ms, {PAPER_MBPS} Mb/s. Estimate at -O2 for Airplane (`results/timing_O2`):"
          f" {o2_total[0]:.0f}-{o2_total[1]:.0f} ms. The times include the `printf` of x0' through the JTAG debug"
          " channel (the platform has no PS UART), a few milliseconds that vary with the debugger.",
          ""]
    return L


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--recompute", action="store_true", help="also run the reference simulation and the board-exact model")
    a = ap.parse_args(argv)
    rows = [compare(name, a.recompute) for name in cl.IMAGES]
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with open(KV / "comparison.csv", "w", newline="") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    write_readme(rows, a.recompute)
    t = timing()
    if t:
        with open(KV / "README.md", "a") as f:
            f.write("\n".join(t))
    files = sorted(p for p in KV.rglob("*") if p.is_file() and p.name != "MANIFEST.sha256")
    (KV / "MANIFEST.sha256").write_text(
        "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(KV)}\n" for p in files))
    for row in rows:
        print(f"{row['image']:7s} bit-exact: {row['bit_exact']}")
    allok = all(row["bit_exact"] for row in rows)
    print("ALL BIT-EXACT" if allok else "MISMATCH")
    return 0 if allok else 1


if __name__ == "__main__":
    sys.exit(main())
