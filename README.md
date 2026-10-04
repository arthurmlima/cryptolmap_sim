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

The comparison of these results with the manuscript is in
[docs/paper_vs_implementation.md](https://github.com/arthurmlima/cryptolmap/blob/main/docs/paper_vs_implementation.md)
of the superproject.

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
analysis/                   Python pipeline: run_all.py, metrics, figures, NIST wrapper
results/                    output of analysis/run_all.py (tables, figures, images)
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
* AMD/Xilinx Vitis HLS (2023.1, or Vitis 2025.2 as tested) for the PL model;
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
  the multiply and subtract.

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

