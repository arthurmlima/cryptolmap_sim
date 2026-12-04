# cryptolmap_sim: image-encryption tests

Statistical and security tests of the image cipher of the manuscript
*"Cryptographic SoC Architecture Based on Finite-Precision Arithmetic and
Chaotic Systems"* (entropy, histogram, correlation, NPCR/UACI, key sensitivity,
noise, information loss, NIST SP 800-22), for two implementations of the
algorithm:

| model | what it is | where |
|---|---|---|
| `reference` | the algorithm of the manuscript in C++ (gcc, IEEE **double**), mu' = 128, mu'' = 256 | [common/main.cpp](common/main.cpp) |
| `board` | **bit-exact model of the HW/SW board**: FPGA part from the Vitis HLS model of the synthesized kernel (validated against C/RTL co-simulation), ARM part = the board source `sw/appcpp/src/encrypto.cpp` compiled for AArch64 + newlib and run under QEMU. Produces the same cipher images as `reference`, bit for bit | [board_exact/](board_exact/) |

Everything runs on Linux without the board. One command regenerates all
tables and figures:

```bash
python3 analysis/run_all.py          # ~7 min on 24 cores
```

## Note on y^2

The second interval extension `mu*y - mu*y^2` computes y^2 as the IEEE-754
product `y*y`, like the FPGA kernel and the ARM code. `std::pow(y,2)` is not
correctly rounded (glibc differs from `y*y` in about 1 of 1200 calls), and the
chaotic map would amplify that difference into results that depend on the C
library.

## Layout

```
Images/                     the six 512x512 benchmark images (plane = Airplane, lake = Sailboat)
common/main.cpp             reference implementation
common/parameters.h
common/build_reference.sh   builds it (g++ + Crypto++), manuscript parameters
common/cryptolmap_encrypt.m MATLAB: encrypt with the 'reference' or 'board' model
common/cryptolmap_decrypt.m MATLAB: inverse permutation + XOR
board_exact/                bit-exact board model (PL + PS), see below
board_exact/timing/         Cortex-A53 timing estimate of the ARM part (QEMU plugin, llvm-mca)
analysis/                   Python pipeline: run_all.py, metrics, figures, NIST wrapper;
                            dynamics.py, keyspace.py, throughput.py (see below)
results/                    output of the analysis scripts (tables, figures, images, timing/)
Entropy_histogram_correlation/, Differential_analysis/, Sensitivity_analysis/,
Noise/, Information_loss/, NIST/   the MATLAB test scripts (main.m in each folder)
Dynamical_analysis/         bifurcation diagram, Lyapunov exponent, return maps (MATLAB)
reference_ciphers/          cipher images of the six benchmark images (board-exact = reference), with checksums
Differential_analysis/results_*_manuscript.csv   the 100 NPCR/UACI runs behind the manuscript's table
Install/, script_install.txt  former Windows (MSYS2) setup, not maintained
```

## Requirements

Reference model and statistics:

```bash
sudo apt install g++ libcrypto++-dev python3-numpy python3-scipy python3-pil python3-matplotlib
#   (or: pip install -r analysis/requirements.txt)
analysis/get_sts.sh             # downloads and builds NIST STS 2.1.2 into .tools/
```

Board model (in addition):

* the superproject checkout (`git clone --recursive`), which provides
  `../cryptolmap_hls` (FPGA kernel) and `../sw/appcpp/src` (ARM code);
* AMD/Xilinx Vitis HLS (2023.1, or Vitis 2024.2 / 2025.2 as tested) for the PL model;
* an `aarch64-none-elf` toolchain and `qemu-aarch64`:

  ```bash
  board_exact/scripts/get_tools.sh   # Arm GNU Toolchain 12.2 + qemu-user-static into .tools/, no root needed
  ```

  The Vitis `aarch64-none-elf` toolchain (`$XILINX_VITIS/gnu/aarch64`) is used
  instead when present. Paths can be overridden with `AARCH64_PREFIX`,
  `QEMU_AARCH64`, `SW_SRC`, `HLS_ROOT` (see `board_exact/scripts/env.sh`).

MATLAB (R2021a or newer, Image Processing and Statistics toolboxes) is only
needed for the `main.m` scripts.

## Python pipeline

```bash
python3 analysis/run_all.py                                   # reference and board models
python3 analysis/run_all.py --models board --runs 20          # quicker
python3 analysis/run_all.py --models board --pl cosim         # benchmark ciphers from the stored RTL co-simulation
```

For each model, `results/<model>/` receives:

| file | content |
|---|---|
| `metrics.csv` | per image: correlation H/V/D and entropy (plain, cipher), chi-square of the cipher histogram, keystream entropy and period; board: `m_perm` and the permutation-sequence statistics |
| `npcr_uaci_runs.csv`, `npcr_uaci.csv` | 100 runs per image (random pixel + 1, seeded), scores, p-values and pass rates against Wu et al. (alpha = 0.05) |
| `key_sensitivity.csv` | Diff for x0'' -/+ 1e-14 |
| `noise_loss.csv` | PSNR of the decrypted Airplane after salt & pepper, Gaussian noise and block loss |
| `nist.csv`, `nist.json` | NIST SP 800-22 p-values of every keystream (byte order; Airplane also in the bit-plane order of the manuscript) |
| `cosim_check.csv` | board: PL model vs RTL co-simulation, per image |
| `images/` | permuted, cipher and keystream images, decrypted noisy images (reference and board only) |

`results/board_vs_reference.csv` compares the two models bit for bit
(benchmark ciphers, every NPCR/UACI run, every key-sensitivity run),
`results/tables.md` puts every result next to the manuscript's values and
`results/figures/` holds the figures. All random choices are seeded; two runs
give identical files.

## Further analyses

```bash
python3 analysis/dynamics.py     # Section 2: Eq. (1) example, Table 1 (Lyapunov exponents), Figs. 1-4, Eqs. (4)-(5)
python3 analysis/keyspace.py     # Table 3 (SHA-256), key space, 1-ulp key sensitivity, plaintext attacks (~3 min)
```

| output | content |
|---|---|
| `results/dynamics.json`, `results/figures/dynamics_*.png` | Lyapunov exponents next to Table 1, return maps, bifurcation diagrams, Lyapunov spectra, the fixed point 299/399 of Eqs. (4)-(5) |
| `results/keyspace.json`, `results/figures/keyspace_cipher_only.png` | SHA-256 of the six images vs Table 3; distribution of the hash sums S1, S2 (4,081 values); Diff for x0', x0'' -/+ 1 ulp; a one-pixel change of Airplane with the same S1, S2; keystream recovery from a chosen constant image; recovery of Airplane from its cipher image with the implemented offsets c1 = 0.1, c2 = 0.3 |

`keyspace.py` builds the reference model with `-DPERM_IC_DELTA=` /
`-DDIFF_IC_DELTA=` (perturbation of x0' / x0'', 0 by default).

## Throughput (ARM timing estimate)

```bash
board_exact/scripts/get_timing_tools.sh           # QEMU 9.2 with plugins + llvm-mca 18 into .tools/ (once, ~10 min)
board_exact/scripts/ps_timing.sh plane            # one image -> results/timing/plane/{profile.txt,a53.json}
PS_OPT=-O2 board_exact/scripts/ps_timing.sh plane results/timing_O2   # what-if: ARM code at -O2
python3 analysis/throughput.py                    # system throughput -> results/throughput.{md,csv}
```

`ps_timing.sh` runs `board_exact/timing/ps_timing.cpp` (the work of
`helloworld.cpp` between its timer marks, with the board's `encrypto.cpp`,
compiler, `-O0` and newlib) under QEMU with the plugin
`board_exact/timing/ps_profile.c`. The plugin counts instructions per timer
phase, conditional branches with a gshare predictor, and data accesses through
an A53-sized L1D/L2 cache simulation. `board_exact/timing/a53_cycles.py` turns
the profile into Cortex-A53 cycles with the LLVM in-order machine model
(`llvm-mca -mcpu=cortex-a53`). `throughput.py` adds the FPGA latency of the
RTL co-simulation, the loop latency of the HLS report and the clocks and
timing of the hardware build (`hw/cryptolmap.xsa`, `hw/reports/summary.txt`), so
it needs `scripts/run.sh csynth` in `cryptolmap_hls` and `hw/build.tcl` (or
`build_all.sh`) to have run.

## Board-exact model

```
plain image ──► PL model ─────────────────► keystream.bin, m_perm.txt
                (cryptolmap_hls/scripts/pl_model.sh: Vitis HLS C simulation
                 of the FPGA kernel, or the stored RTL co-simulation outputs)
                         │
                         ▼
             PS model: sw/appcpp/src/encrypto.cpp (unmodified) + ps_main.cpp
             aarch64-none-elf-g++ -O0, newlib, run by qemu-aarch64
                         │
                         ▼
             permuted.raw, cipher.raw, pixel_position.bin, s1.bin
```

```bash
board_exact/scripts/build_ps.sh                       # build the ARM model
python3 ../cryptolmap_hls/scripts/img2raw.py Images/plane.tif plane.raw
board_exact/scripts/encrypt_board.sh plane.raw out/plane            # PL model
board_exact/scripts/encrypt_board.sh -p cosim plane.raw out/plane   # RTL co-sim keystream
board_exact/scripts/encrypt_board.sh -d 1e-14 plane.raw out/plane_p  # x0'' + 1e-14
```

What makes the model exact:

* **FPGA**: the RTL co-simulation is the synthesized hardware. The kernel uses
  only correctly rounded IEEE-754 double operations, so the Vitis C simulation
  gives the same keystream (checked against the RTL, see
  `cryptolmap_hls/results`).
* **ARM**: the permutation is computed by the board's own source with the
  board's compiler family and C library (newlib `qsort`, `modf`), at `-O0` like
  the `Debug` configuration used on the board (and by `sw/build_sw.sh`);
  `-O3` gives the same result (`PS_OPT=-O3` to try).
  `logmap_perm` is compiled with `fp-contract=off`, so no compiler may fuse
  the multiply and subtract. With mu' = 128, a power of two, a fused
  multiply-subtract would round the same; with mu' = 127.5, 128.5 or 129 it
  changes every value of S_1 at `-O2`.

## MATLAB scripts

Each test folder has a `main.m`. Open it, choose `MODEL = "reference"` or
`"board"` and `IMAGE`, and run it from that folder (or
`matlab -batch main`). They call `common/cryptolmap_encrypt.m`, which builds
and runs the selected model; the old Windows/WSL paths are gone.

| folder | test |
|---|---|
| `Entropy_histogram_correlation` | entropy, histograms, correlation coefficients and scatter plots |
| `Differential_analysis` | 100 runs of NPCR/UACI, writes `results_<image>_<model>.csv` |
| `Sensitivity_analysis` | key sensitivity: x0'' - 1e-14 |
| `Noise` | Gaussian / salt & pepper noise on the cipher image, decryption |
| `Information_loss` | block removal (256x256 or 512x256), decryption |
| `NIST` | writes the keystream bits to `NIST.txt` (`BIT_ORDER = "byte"` or `"bitplane"`) |

The reference executable can also be used directly:

```bash
mkdir -p run/Text && common/build_reference.sh run/ref run
cd run && ./ref ../plane.raw        # Text/{plain,permuted,precipher,cipher,pixel_position}.image
```

