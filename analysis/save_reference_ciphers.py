#!/usr/bin/env python3
"""Reference cipher images of the six benchmark images, produced by the
implementation that follows the manuscript.

Every image is encrypted with the reference simulation (common/main.cpp) and
with the board-exact model (FPGA kernel + ARM code); the files are written only
if both give the same keystream, permutation and cipher, bit for bit. When the
RTL co-simulation of an image is available (cryptolmap_hls/results/cosim), its
keystream and x0' are checked too.

    python3 analysis/save_reference_ciphers.py           # rewrite reference_ciphers/
    python3 analysis/save_reference_ciphers.py --check   # verify the stored files

reference_ciphers/<image>/
    cipher.png          cipher image, 8-bit grayscale (lossless)
    cipher.raw          the same, 512*512 bytes, row-major
    permuted.raw        permuted plain image (before the XOR)
    keystream.bin       512*512 keystream bytes (FPGA output)
    pixel_position.bin  int32 little-endian: plain index of every permuted pixel
    info.json           SHA-256 of the plain image, x0', x0'', checks
reference_ciphers/MANIFEST.sha256   checksums of every file (sha256sum -c)
"""
import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path

import numpy as np
from PIL import Image

import cryptolmap as cl

OUT = cl.SIM_ROOT / "reference_ciphers"
BUILD = cl.SIM_ROOT / "build" / "analysis" / "reference_ciphers"
COSIM = cl.SIM_ROOT.parent / "cryptolmap_hls" / "results" / "cosim"
FILES = ["cipher.png", "cipher.raw", "permuted.raw", "keystream.bin", "pixel_position.bin", "info.json"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fnv1a32(data: bytes) -> str:
    """Checksum printed by the board application (sw/appcpp/src/helloworld.cpp)."""
    h = 2166136261
    for b in data:
        h = ((h ^ b) * 16777619) & 0xFFFFFFFF
    return f"0x{h:08x}"


def encrypt_both(name: str):
    img = cl.load_image(name)
    ref = cl.ReferenceModel(BUILD / "reference").encrypt(img)
    brd = cl.BoardModel(BUILD / "board").encrypt(img, name=name)
    same = {k: bool(np.array_equal(ref[k], brd[k])) for k in ("keystream", "position", "permuted", "cipher")}
    if not all(same.values()):
        raise SystemExit(f"{name}: board-exact model and reference differ: {same}")
    ic = cl.initial_conditions(img)
    info = {
        "image": name,
        "manuscript_name": cl.IMAGES[name],
        "plain_sha256": hashlib.sha256(img.tobytes()).hexdigest(),
        "x0_permutation": ic["x0_perm"],
        "x0_diffusion": ic["x0_diff"],
        "m_perm_register": brd["m_perm"],
        "parameters": {"mu_permutation": 128, "mu_diffusion": 256, "dt": 10, "precision": "IEEE-754 double"},
        "board_exact_equals_reference": True,
        "cipher_fnv1a32": fnv1a32(brd["cipher"].astype(np.uint8).tobytes()),
        "cipher_first_bytes": [int(v) for v in brd["cipher"].reshape(-1)[:8]],
    }
    rtl = COSIM / name
    if (rtl / "compare.txt").exists() and "BIT-EXACT" in (rtl / "compare.txt").read_text():
        k_rtl = np.fromfile(rtl / "keystream.bin", np.uint8)
        m_rtl = (rtl / "m_perm.txt").read_text().split()[1]
        info["rtl_cosimulation"] = {
            "keystream_identical": bool(np.array_equal(k_rtl, brd["keystream"].reshape(-1))),
            "m_perm_identical": m_rtl == brd["m_perm"],
        }
    else:
        info["rtl_cosimulation"] = "not available for this image"
    return img, brd, info


def write(name, brd, info, d: Path):
    d.mkdir(parents=True)
    Image.fromarray(brd["cipher"]).save(d / "cipher.png")
    brd["cipher"].astype(np.uint8).tofile(d / "cipher.raw")
    brd["permuted"].astype(np.uint8).tofile(d / "permuted.raw")
    brd["keystream"].astype(np.uint8).tofile(d / "keystream.bin")
    brd["position"].astype("<i4").tofile(d / "pixel_position.bin")
    (d / "info.json").write_text(json.dumps(info, indent=1) + "\n")


def check():
    manifest = OUT / "MANIFEST.sha256"
    if not manifest.exists():
        raise SystemExit(f"{manifest} not found")
    bad = 0
    for line in manifest.read_text().splitlines():
        digest, rel = line.split(maxsplit=1)
        p = OUT / rel
        if not p.exists() or sha256(p) != digest:
            print(f"CHANGED OR MISSING: {rel}")
            bad += 1
    for name in cl.IMAGES:
        img, brd, info = encrypt_both(name)
        d = OUT / name
        stored = np.fromfile(d / "cipher.raw", np.uint8).reshape(cl.H, cl.W)
        ok = np.array_equal(stored, brd["cipher"]) and np.array_equal(
            np.fromfile(d / "keystream.bin", np.uint8), brd["keystream"].reshape(-1))
        dec = cl.decrypt(stored, np.fromfile(d / "keystream.bin", np.uint8),
                         np.fromfile(d / "pixel_position.bin", "<i4").astype(np.int64))
        ok = ok and np.array_equal(dec, img)
        print(f"{name:7s} stored cipher == recomputed (reference and board) and decrypts to the plain image: {ok}")
        bad += not ok
    print("OK" if bad == 0 else f"{bad} PROBLEM(S)")
    return bad


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    if a.check:
        sys.exit(1 if check() else 0)

    results = {name: encrypt_both(name) for name in cl.IMAGES}
    # write into a fresh directory, then replace the old one: no stale file survives
    tmp = OUT.with_name(OUT.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    for name, (img, brd, info) in results.items():
        write(name, brd, info, tmp / name)
        print(f"{name:7s} x0'={info['x0_permutation']:.7f} x0''={info['x0_diffusion']:.7f} "
              f"board==reference  RTL: {info['rtl_cosimulation']}")
    readme = OUT / "README.md"
    if readme.exists():
        shutil.copy(readme, tmp / "README.md")
    lines = [f"{sha256(p)}  {p.relative_to(tmp)}" for name in cl.IMAGES for p in sorted((tmp / name).iterdir())]
    (tmp / "MANIFEST.sha256").write_text("\n".join(lines) + "\n")
    shutil.rmtree(OUT, ignore_errors=True)
    tmp.rename(OUT)
    print(f"written {OUT}")


if __name__ == "__main__":
    main()
