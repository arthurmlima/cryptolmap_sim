#!/usr/bin/env python3
"""Throughput of the SoC from the implementation (no board).

    python3 analysis/throughput.py            (after board_exact/scripts/ps_timing.sh <image>)

Throughput as printed by sw/appcpp/src/helloworld.cpp: bits of the image /
time from TimeResults.startTimer() to TimeResults.Get_end_bitxor(), in Mb/s
(10^6 bit/s). The time line of helloworld.cpp:

  t = 0        start of the DMA transfers (the PL starts the SHA-256)
  T_hash       x0' written by the PL (AXI-Lite m_perm), the ARM leaves its polling loop
  T_hash + T_arm(Steps 5-9)      ARM: printf, logmap_perm, sort, permutation
  T_pl         PL: keystream complete (DMA S2MM done, RxDone)
  max(...) + T_arm(Step 16)      ARM: bit-XOR with the keystream

  T_total = T_hash + max(T_arm(Steps 5-9), T_pl - T_hash) + T_arm(Step 16)

PL: latency of the RTL co-simulation (cryptolmap_hls/results/cosim, cycles)
at the PL clock of the hardware platform (hw/cryptolmap.xsa); T_hash = cycles
before the diffusion loop (co-simulation latency minus the loop latency of
the HLS report logmap_csynth.rpt of `cryptolmap_hls/scripts/run.sh csynth`).
Needs the hardware build for the clocks and the timing (hw/cryptolmap.xsa,
hw/reports/summary.txt).
ARM: Cortex-A53 estimate of board_exact/scripts/ps_timing.sh
(results/timing/<image>/a53.json), fast and slow bounds.
Not modelled (each well below 1 ms): cache flush of the DMA buffers before the
transfer, AXI Timer register reads, the two DMA interrupts.

Writes results/throughput.md and results/throughput.csv.
"""
import csv
import json
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cryptolmap as cl  # noqa: E402

SIM = Path(__file__).resolve().parent.parent
SUPER = SIM.parent
HLS = SUPER / "cryptolmap_hls"
HW = SUPER / "hw"
BITS = 512 * 512 * 8
PAPER_MBPS = 3.395


def hwh_param(xsa: Path, name: str) -> float:
    # the XSA holds one .hwh per block design and per IP with its own hand-off file
    # (Vivado 2024.2: design_1_axi_smc_hpc0_0.hwh comes first): search all of them
    with zipfile.ZipFile(xsa) as z:
        for hwh in (n for n in z.namelist() if n.endswith(".hwh")):
            m = re.search(rf'NAME="{name}" VALUE="([^"]+)"', z.read(hwh).decode())
            if m:
                return float(m.group(1))
    raise KeyError(f"{name} not found in the .hwh files of {xsa}")


def cosim_cycles(image: str) -> int | None:
    rpt = HLS / "results" / "cosim" / image / "cosim.rpt"
    if not rpt.exists():
        return None
    m = re.search(r"\|\s*Verilog\|\s*Pass\|\s*(\d+)\|", rpt.read_text())
    return int(m.group(1)) if m else None


def logmap_report() -> str:
    for p in (HLS / "results" / "csynth" / "logmap_csynth.rpt",
              HLS / "build" / "cryptolmap" / "solution1" / "syn" / "report" / "logmap_csynth.rpt"):
        if p.exists():
            return p.read_text()
    sys.exit("logmap_csynth.rpt not found: run cryptolmap_hls/scripts/run.sh csynth first")


def logmap_cycles() -> int:
    text = logmap_report()
    m = re.search(r"\|\s*(\d+)\|\s*(\d+)\|\s*[\d.]+ ms\|", text)
    return int(m.group(1))


def logmap_loop() -> dict:
    text = logmap_report()
    m = re.search(r"\|- VITIS_LOOP_100_2\s*\|\s*(\d+)\|\s*\d+\|\s*(\d+)\|[^|]*\|[^|]*\|\s*(\d+)\|\s*(\w+)\|", text)
    return {"latency": int(m.group(1)), "iteration_latency": int(m.group(2)), "trip": int(m.group(3)),
            "pipelined": m.group(4)}


def system_time(r: dict, bound: str, f_apu: float, t_hash: float, t_pl: float) -> dict:
    """Times (s) of the ARM phases and of the whole encryption for one a53.json."""
    scale = r["a53_hz"] / f_apu          # a53.json is computed at its own clock: rescale to the platform's
    ph = {int(k): v[f"cycles_{bound}"] / r["a53_hz"] * scale for k, v in r["phases"].items()}
    perm = ph[1] + ph[2] + ph[3] + ph[4]
    total = t_hash + max(perm, t_pl - t_hash) + ph[5]
    return {"phase": ph, "perm": perm, "xor": ph[5], "total": total}


def timeline(path: Path, name: str, t_hash: float, t_pl: float, fast: dict, slow: dict):
    fig, ax = plt.subplots(figsize=(10, 2.6))
    ms = 1e3
    ax.barh(1, t_hash * ms, color="#8172B2", label="SHA-256 + x0' (PL)")
    ax.barh(1, (t_pl - t_hash) * ms, left=t_hash * ms, color="#C44E52", label="diffusion map + keystream (PL)")
    colors = {1: "#4C72B0", 2: "#DD8452", 3: "#55A868", 5: "#937860"}
    labels = {1: "logmap_perm (ARM)", 2: "sort (ARM)", 3: "permutation (ARM)", 5: "bit-XOR (ARM)"}
    for b, alpha, y in ((fast, 1.0, 0.18), (slow, 0.45, -0.18)):
        t = t_hash
        ax.barh(0 + y, t_hash * ms, height=0.34, color="#cccccc", alpha=alpha,
                label="ARM waits for x0'" if b is fast else None)
        for p in (1, 2, 3, 4, 5):
            if p == 5:
                t = max(t, t_pl)
            d = b["phase"][p]
            if p in colors:
                ax.barh(0 + y, d * ms, left=t * ms, height=0.34, color=colors[p], alpha=alpha,
                        label=labels[p] if b is fast else None)
            t += d
    ax.set_yticks([0.18, -0.18, 1]); ax.set_yticklabels(["ARM (fast bound)", "ARM (slow bound)", "PL"])
    ax.axvline(BITS / PAPER_MBPS / 1e3, color="k", ls="--", lw=1)
    ax.text(BITS / PAPER_MBPS / 1e3, 1.45, f" manuscript {PAPER_MBPS} Mb/s", fontsize=8, va="center")
    ax.set_xlabel("time from startTimer() (ms)")
    ax.set_ylim(-0.5, 1.7)
    ax.set_title(f"{name}: time line of one encryption on the KV260 (estimate)", fontsize=10)
    ax.legend(fontsize=7, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.32))
    fig.tight_layout()
    fig.savefig(path, dpi=120, bbox_inches="tight")
    plt.close(fig)


def main():
    xsa = HW / "cryptolmap.xsa"
    f_apu = hwh_param(xsa, "PSU__CRF_APB__ACPU_CTRL__ACT_FREQMHZ") * 1e6
    f_pl = hwh_param(xsa, "PSU__CRL_APB__PL0_REF_CTRL__ACT_FREQMHZ") * 1e6
    summary = (HW / "reports" / "summary.txt").read_text()
    wns = float(re.search(r"setup WNS\s+(-?[\d.]+)", summary).group(1))
    fmax = float(re.search(r"fmax\s+([\d.]+)", summary).group(1)) * 1e6
    loop = logmap_loop()
    lat_logmap = logmap_cycles()

    rows = []
    for image in cl.IMAGES:
        a53 = SIM / "results" / "timing" / image / "a53.json"
        if not a53.exists():
            continue
        r = json.loads(a53.read_text())
        cyc = cosim_cycles(image) or cosim_cycles("plane")   # fixed latency (no data-dependent loop)
        t_pl = cyc / f_pl
        t_hash = (cyc - lat_logmap) / f_pl
        row = {"image": image, "paper_name": cl.IMAGES[image], "pl_cycles": cyc, "t_hash_ms": t_hash * 1e3,
               "t_pl_ms": t_pl * 1e3, "arm_insns": r["total"]["insns"]}
        st = {}
        for b in ("fast", "slow"):
            st[b] = system_time(r, b, f_apu, t_hash, t_pl)
            row[f"arm_perm_ms_{b}"] = st[b]["perm"] * 1e3
            row[f"arm_sort_ms_{b}"] = st[b]["phase"][2] * 1e3
            row[f"arm_xor_ms_{b}"] = st[b]["xor"] * 1e3
            row[f"total_ms_{b}"] = st[b]["total"] * 1e3
            row[f"mbps_{b}"] = BITS / st[b]["total"] / 1e6
        rows.append(row)
        if image == "plane":
            timeline(SIM / "results" / "figures" / "throughput_timeline_plane.png", cl.IMAGES[image],
                     t_hash, t_pl, st["fast"], st["slow"])
    if not rows:
        sys.exit("no results/timing/<image>/a53.json: run board_exact/scripts/ps_timing.sh <image> first")

    out = SIM / "results"
    with open(out / "throughput.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.4f}" if isinstance(v, float) else v) for k, v in r.items()})

    p = rows[0]
    pl_mbps = BITS / (p["pl_cycles"] / f_pl) / 1e6
    lines = [
        "# Throughput from the implementation",
        "",
        "Generated by `analysis/throughput.py`. Throughput = 512 x 512 x 8 bits / time from "
        "`startTimer()` to `Get_end_bitxor()` of `sw/appcpp/src/helloworld.cpp`, in Mb/s (10^6 bit/s).",
        "",
        f"Platform (`hw/cryptolmap.xsa`): Cortex-A53 {f_apu / 1e6:.3f} MHz, PL clock {f_pl / 1e6:.3f} MHz "
        f"(timing met, WNS {wns:+.3f} ns, at most {fmax / 1e6:.1f} MHz).",
        "",
        "## Programmable logic (RTL co-simulation, exact)",
        "",
        "| | cycles | time at the PL clock | time at the maximum frequency |",
        "|---|---|---|---|",
        f"| SHA-256 + x0' (before the diffusion loop) | {p['pl_cycles'] - lat_logmap:,} | "
        f"{(p['pl_cycles'] - lat_logmap) / f_pl * 1e3:.2f} ms | {(p['pl_cycles'] - lat_logmap) / fmax * 1e3:.2f} ms |",
        f"| diffusion loop: {loop['trip']:,} iterations x {loop['iteration_latency']} cycles, not pipelined "
        f"(loop-carried dependency) | {loop['latency']:,} | {loop['latency'] / f_pl * 1e3:.2f} ms | "
        f"{loop['latency'] / fmax * 1e3:.2f} ms |",
        f"| whole kernel (co-simulation, every image) | {p['pl_cycles']:,} | {p['t_pl_ms']:.2f} ms | "
        f"{p['pl_cycles'] / fmax * 1e3:.2f} ms |",
        f"| PL throughput | | {pl_mbps:.2f} Mb/s | {BITS / (p['pl_cycles'] / fmax) / 1e6:.2f} Mb/s |",
        "",
        "## ARM Cortex-A53 (estimate) and system",
        "",
        "ARM: instructions counted exactly (QEMU, application code at -O0 with its compiler and C library); "
        "cycles from the LLVM Cortex-A53 model, a gshare branch predictor and an L1D/L2 cache simulation "
        "(`board_exact/timing`). fast/slow = bounds of the estimate.",
        "",
        "| Image | ARM instructions | ARM Steps 5-9 (ms) | of which sort (ms) | ARM XOR (ms) | PL keystream (ms) | "
        "total (ms) | throughput (Mb/s) |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['paper_name']} | {r['arm_insns']:,} | {r['arm_perm_ms_fast']:.0f} - {r['arm_perm_ms_slow']:.0f} | "
            f"{r['arm_sort_ms_fast']:.0f} - {r['arm_sort_ms_slow']:.0f} | {r['arm_xor_ms_fast']:.1f} - "
            f"{r['arm_xor_ms_slow']:.1f} | {r['t_pl_ms']:.1f} | {r['total_ms_fast']:.0f} - {r['total_ms_slow']:.0f} | "
            f"{r['mbps_slow']:.2f} - {r['mbps_fast']:.2f} |")
    o2 = SIM / "results" / "timing_O2" / "plane" / "a53.json"
    if o2.exists():
        r = json.loads(o2.read_text())
        f, sl = (system_time(r, b, f_apu, p["t_hash_ms"] / 1e3, p["t_pl_ms"] / 1e3) for b in ("fast", "slow"))
        lines += [
            "",
            "What-if, not the application's setting: the same ARM code compiled with -O2 "
            "(`PS_OPT=-O2 board_exact/scripts/ps_timing.sh plane results/timing_O2`; same cipher):",
            "",
            "| Image | ARM instructions | ARM Steps 5-9 (ms) | of which sort (ms) | ARM XOR (ms) | total (ms) | throughput (Mb/s) |",
            "|---|---|---|---|---|---|---|",
            f"| Airplane, -O2 | {r['total']['insns']:,} | {f['perm'] * 1e3:.0f} - {sl['perm'] * 1e3:.0f} | "
            f"{f['phase'][2] * 1e3:.0f} - {sl['phase'][2] * 1e3:.0f} | {f['xor'] * 1e3:.1f} - {sl['xor'] * 1e3:.1f} | "
            f"{f['total'] * 1e3:.0f} - {sl['total'] * 1e3:.0f} | {BITS / sl['total'] / 1e6:.2f} - {BITS / f['total'] / 1e6:.2f} |",
        ]
    lines += [
        "",
        f"Manuscript (Table 2): {PAPER_MBPS} Mb/s, i.e. {BITS / PAPER_MBPS / 1e3:.1f} ms per image.",
        "",
    ]
    (out / "throughput.md").write_text("\n".join(lines))
    print("\n".join(lines))


if __name__ == "__main__":
    main()
