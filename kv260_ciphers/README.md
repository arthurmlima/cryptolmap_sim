# Cipher images computed by the KV260

What the board computed for the six benchmark images, read from its memory after each run
(superproject: `IMAGE_RAW=<image.raw> DUMP_DIR=<dir> xsdb sw/run_jtag.tcl`; Vivado/Vitis 2024.2
build, application at `-O0`). Files of `<image>/`:

| file | content |
|---|---|
| `cipher.raw`, `cipher.png` | cipher image, 512x512 bytes, row-major (PNG: lossless copy) |
| `permuted.raw` | permuted plain image, before the XOR |
| `keystream.bin` | keystream sent by the FPGA (low byte of each word of the DMA buffer) |
| `m_perm.txt` | 64-bit x0' register of the FPGA kernel (AXI-Lite offset 0x20) |
| `jtag_uart.log` | output of the program: x0', timing report, throughput, checksum |

## Comparison with the simulation

`python3 analysis/kv260_compare.py --recompute`. Every comparison is byte for byte over the 262,144 bytes of an image.

| image | x0' register (board = simulation) | keystream | permuted | cipher | images of the statistical tests | RTL co-simulation | simulation run now | board checksum | decrypts | bit-exact |
|---|---|---|---|---|---|---|---|---|---|---|
| Airplane | `0x3fce83126e978d50` (yes) | yes | yes | yes | yes | yes | yes | `0x911dcb6b` | yes | yes |
| Baboon | `0x3fce7ced916872b0` (yes) | yes | yes | yes | yes | yes | yes | `0x47f66770` | yes | yes |
| Couple | `0x3fcd45a1cac08313` (yes) | yes | yes | yes | yes | yes | yes | `0xf7206793` | yes | yes |
| Gray | `0x3fc9ced916872b02` (yes) | yes | yes | yes | yes | yes | yes | `0xe4649dc2` | yes | yes |
| Sailboat | `0x3fcbb4395810624e` (yes) | yes | yes | yes | yes | yes | yes | `0xfdf5eccd` | yes | yes |
| Tank | `0x3fd04ed916872b02` (yes) | yes | yes | yes | yes | yes | yes | `0x511fd0fd` | yes | yes |

Columns:

- *x0' register*: read from the FPGA kernel on the board; equal to `m_perm_register` of
  `reference_ciphers/<image>/info.json`, to the board-exact model and to the RTL co-simulation.
- *keystream, permuted, cipher*: equal to `reference_ciphers/<image>/` (written only where the reference
  simulation and the board-exact model agree bit for bit).
- *images of the statistical tests*: keystream, permuted and cipher images equal to
  `results/reference/images` and `results/board/images`, from which `analysis/run_all.py` computes
  Tables 4-6: the statistics of the paper's Section 4.2 hold for the board's cipher images as they are.
- *RTL co-simulation*: keystream equal to `cryptolmap_hls/results/cosim/<image>/keystream.bin`.
- *simulation run now*: keystream, permuted and cipher equal to a fresh run of the reference simulation
  (`common/main.cpp`) and of the board-exact model.
- *board checksum*: FNV-1a-32 printed by the program = that of `cipher.raw` = `cipher_fnv1a32` of the
  reference.
- *decrypts*: the board's cipher image, decrypted with the board's keystream and the permutation, gives the
  plain image.

Details per comparison (number of equal bytes): `comparison.csv`. Checksums of the files: `MANIFEST.sha256`.
## Timing on the board

Medians of repeated runs (`timing/<O0|O2>/<image>_run<k>.log`, all values in `timing/timing.csv`), timer of
`helloworld.cpp` (AXI Timer at 99.999 MHz), A53 at 1050 MHz. Estimate: `results/throughput.csv`
(A53 timing model, fast-slow bounds) and the RTL co-simulation.

| image | runs | diffusion map on the FPGA (co-simulation) | x0' at the ARM (co-simulation) | sort, Step 8 (estimate) | total at -O0 (estimate) | Mb/s at -O0 (estimate) | total at -O2 | Mb/s at -O2 |
|---|---|---|---|---|---|---|---|---|
| Airplane | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 233.7 ms (353-457) | 305.8 ms (435-568) | 6.86 (3.69-4.82) | 180.7 ms | 11.61 |
| Baboon | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 237.0 ms (359-469) | 309.2 ms (441-581) | 6.78 (3.61-4.75) | 182.8 ms | 11.47 |
| Couple | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 234.3 ms (355-457) | 306.9 ms (437-569) | 6.83 (3.68-4.80) | 179.3 ms | 11.70 |
| Gray | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 234.8 ms (355-459) | 307.1 ms (438-571) | 6.83 (3.67-4.79) | 180.2 ms | 11.64 |
| Sailboat | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 235.6 ms (357-462) | 308.5 ms (439-575) | 6.80 (3.65-4.78) | 180.5 ms | 11.62 |
| Tank | 3 + 2 | 76.027 ms (76.024) | 3.73 ms (3.57) | 234.7 ms (355-460) | 306.9 ms (438-572) | 6.83 (3.67-4.79) | 179.8 ms | 11.66 |

Paper (Table 2): 617.7 ms, 3.395 Mb/s. Estimate at -O2 for Airplane (`results/timing_O2`): 236-304 ms. The times include the `printf` of x0' through the JTAG debug channel (the platform has no PS UART), a few milliseconds that vary with the debugger.
