#!/usr/bin/env python3
"""Cortex-A53 cycle estimate of the ARM part of the cryptosystem.

    python3 board_exact/timing/a53_cycles.py <ps_timing.elf> <profile.txt> [--json out.json]

Combines
  * the dynamic profile written by the QEMU plugin ps_profile.c (execution
    count of every translation block (TB) per phase, conditional branches and
    gshare mispredictions, L1D/L2 misses of an A53-sized cache hierarchy), and
  * the cost of every executed TB on an in-order Cortex-A53, from the LLVM
    machine model (llvm-mca -mcpu=cortex-a53, steady state of the block
    repeated 200 times),
into cycles per phase:

  cycles = sum_TB exec(TB) * mca_cycles(TB)
         + mispredictions * BRANCH_PENALTY
         + (L1D misses that hit L2) * L2_PENALTY
         + (L2 misses) * DRAM_PENALTY

Two bounds are given. "fast": llvm-mca assumes loads never wait for older
stores (-noalias=true) and only the L2 misses that are not sequential
(not covered by the prefetcher) pay the DRAM latency. "slow": loads wait for
older stores (-noalias=false, the -O0 code reloads every variable it has just
stored) and every L2 miss pays the DRAM latency.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

A53_HZ = 1.05e9
BRANCH_PENALTY = 8        # cycles, A53 8-stage pipeline (branch resolved in the execute stage)
L2_PENALTY = 9            # cycles, L2 hit (~13 cycles load-to-use) minus the L1 hit latency of the model (4)
DRAM_NS = 120.0           # ns, LPDDR4/DDR4 load latency seen by the A53 through the CCI-400
DRAM_PENALTY = DRAM_NS * 1e-9 * A53_HZ

PHASES = {
    1: "printf of x0' + logmap_perm (Steps 5-7)",
    2: "sort keys + qsort (Step 8)",
    3: "permutation of the image (Step 9)",
    4: "free of the sort buffers",
    5: "malloc + bit-XOR with the keystream (Step 16)",
}

HERE = Path(__file__).resolve().parent
SIM_ROOT = HERE.parent.parent


def find_tool(name, extra):
    for p in extra:
        if p and Path(p).is_file():
            return str(p)
    return shutil.which(name)


def read_profile(path):
    phases, tbs = {}, []
    for line in Path(path).read_text().splitlines():
        f = line.split()
        if not f or f[0] == "#":
            continue
        if f[0] == "phase":
            keys = ["insns", "tbs", "cond", "mispred", "loads", "stores", "l1d_miss", "l2_miss", "l2_miss_seq"]
            phases[int(f[1])] = dict(zip(keys, map(int, f[2:])))
        elif f[0] == "tb":
            tbs.append((int(f[1], 16), int(f[2]), [int(x) for x in f[3:]]))
    return phases, tbs


def disassemble(objdump, elf):
    out = subprocess.run([objdump, "-d", "--no-show-raw-insn", elf], check=True,
                         capture_output=True, text=True).stdout
    insn = {}
    for line in out.splitlines():
        m = re.match(r"^\s*([0-9a-f]+):\s+(.*)$", line)
        if m:
            insn[int(m.group(1), 16)] = m.group(2)
    return insn


BRANCHES = {"b", "br", "ret", "cbz", "cbnz", "tbz", "tbnz", "adr", "adrp"}


def clean(text):
    """objdump text -> assembly llvm-mca accepts.

    Branch and address targets become a label. Calls (bl, blr) become a direct
    branch: llvm-mca charges 100 cycles for a call it cannot follow, while the
    A53 predicts direct calls and returns (return stack) and, here, the single
    target of qsort's indirect call to cmp."""
    text = re.sub(r"//.*$", "", text)
    text = re.sub(r"<[^>]*>", "", text).strip()
    parts = text.split(None, 1)
    mnem = parts[0]
    if mnem in ("bl", "blr"):
        return "b tgt"
    if len(parts) == 2:
        ops = [o.strip() for o in parts[1].split(",")]
        literal = mnem.startswith("ldr") and len(ops) == 2 and "[" not in ops[1]
        if (mnem in BRANCHES or mnem.startswith("b.") or literal) and re.fullmatch(r"[0-9a-f]{4,}", ops[-1]):
            ops[-1] = "tgt"
        text = mnem + " " + ", ".join(ops)
    return text


def mca_cycles(llvm_mca, blocks, noalias, iterations=200):
    src = []
    for name, lines in blocks.items():
        src.append(f"# LLVM-MCA-BEGIN {name}")
        src.extend(lines)
        src.append("# LLVM-MCA-END")
    src.append("tgt:")
    res = subprocess.run([llvm_mca, "-mtriple=aarch64", "-mcpu=cortex-a53", f"-iterations={iterations}",
                          f"-noalias={'true' if noalias else 'false'}"],
                         input="\n".join(src) + "\n", capture_output=True, text=True)
    if res.returncode != 0:
        sys.exit("llvm-mca failed:\n" + res.stderr[:3000])
    cyc, cur = {}, None
    for line in res.stdout.splitlines():
        m = re.match(r"\[\d+\] Code Region - (\S+)", line)
        if m:
            cur = m.group(1)
        m = re.match(r"Total Cycles:\s+(\d+)", line)
        if m and cur:
            cyc[cur] = int(m.group(1)) / iterations
    missing = set(blocks) - set(cyc)
    if missing:
        sys.exit(f"llvm-mca returned no result for {len(missing)} blocks")
    return cyc


def estimate(elf, profile):
    tools = SIM_ROOT / ".tools"
    llvm_mca = find_tool("llvm-mca", [os.environ.get("LLVM_MCA"), tools / "llvm/bin/llvm-mca"])
    prefix = os.environ.get("AARCH64_PREFIX") or next(
        (str(p / "bin/aarch64-none-elf-") for p in sorted(tools.glob("arm-gnu-toolchain-*-aarch64-none-elf"))), "")
    objdump = find_tool("aarch64-none-elf-objdump", [prefix + "objdump" if prefix else None])
    if not llvm_mca or not objdump:
        sys.exit("llvm-mca (LLVM >= 13) and aarch64-none-elf-objdump are required "
                 "(board_exact/scripts/get_timing_tools.sh)")
    llvm_ver = subprocess.run([llvm_mca, "--version"], capture_output=True, text=True).stdout
    llvm_ver = re.search(r"LLVM version (\S+)", llvm_ver).group(1)

    phases, tbs = read_profile(profile)
    insn = disassemble(objdump, elf)
    blocks, used = {}, []
    for pc, n, ex in tbs:
        if not any(ex[p] for p in PHASES if p < len(ex)):
            continue
        lines = []
        for i in range(n):
            t = insn.get(pc + 4 * i)
            if t is None:
                sys.exit(f"address 0x{pc + 4 * i:x} not in the disassembly of {elf}")
            lines.append(clean(t))
        name = f"tb_{pc:x}_{n}"
        blocks[name] = lines
        used.append((name, n, ex))

    result = {"llvm_mca": llvm_ver, "a53_hz": A53_HZ, "branch_penalty": BRANCH_PENALTY,
              "l2_penalty": L2_PENALTY, "dram_ns": DRAM_NS, "phases": {}}
    cyc = {na: mca_cycles(llvm_mca, blocks, noalias=na) for na in (True, False)}
    for p, label in PHASES.items():
        st = phases.get(p, defaultdict(int))
        base = {na: sum(ex[p] * cyc[na][name] for name, n, ex in used if p < len(ex)) for na in cyc}
        l2_hits = st["l1d_miss"] - st["l2_miss"]
        common = st["mispred"] * BRANCH_PENALTY + l2_hits * L2_PENALTY
        fast = base[True] + common + (st["l2_miss"] - st["l2_miss_seq"]) * DRAM_PENALTY
        slow = base[False] + common + st["l2_miss"] * DRAM_PENALTY
        result["phases"][p] = dict(st, label=label, base_cycles_noalias=base[True],
                                   base_cycles_alias=base[False], cycles_fast=fast, cycles_slow=slow,
                                   ms_fast=fast / A53_HZ * 1e3, ms_slow=slow / A53_HZ * 1e3)
    tot = {k: sum(v[k] for v in result["phases"].values())
           for k in ("insns", "cycles_fast", "cycles_slow", "ms_fast", "ms_slow")}
    result["total"] = tot
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("elf")
    ap.add_argument("profile")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args()
    r = estimate(a.elf, a.profile)
    print(f"Cortex-A53 at {A53_HZ / 1e9:.2f} GHz, llvm-mca {r['llvm_mca']} (cortex-a53 model)")
    print(f"{'phase':<48} {'instructions':>13} {'mispred':>9} {'L2 miss':>8} {'ms fast':>8} {'ms slow':>8}")
    for p, v in r["phases"].items():
        print(f"{v['label']:<48} {v['insns']:>13,} {v['mispred']:>9,} {v['l2_miss']:>8,} {v['ms_fast']:>8.1f} {v['ms_slow']:>8.1f}")
    t = r["total"]
    print(f"{'total':<48} {t['insns']:>13,} {'':>9} {'':>8} {t['ms_fast']:>8.1f} {t['ms_slow']:>8.1f}")
    if a.json:
        a.json.write_text(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
