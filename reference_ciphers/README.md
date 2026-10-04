# Reference cipher images

Cipher images of the six benchmark images (`../Images`) produced by the
implementation that follows the manuscript: IEEE double precision,
mu' = 128, mu'' = 256, dt = 10, x0' = 0.1 + hash_1, x0'' = 0.3 + hash_2.

Every file was written only after the reference simulation
(`common/main.cpp`) and the board-exact model (FPGA kernel of
`cryptolmap_hls` + ARM code `sw/appcpp/src`) produced identical results, bit
for bit. `info.json` also records whether the RTL co-simulation of the FPGA
kernel was compared (Airplane and Sailboat).

| file | content |
|---|---|
| `cipher.png`, `cipher.raw` | cipher image (PNG is lossless; RAW = 512*512 bytes, row-major) |
| `permuted.raw` | permuted plain image, before the XOR |
| `keystream.bin` | 512*512 keystream bytes produced by the FPGA |
| `pixel_position.bin` | int32 little-endian: index in the plain image of every permuted pixel (decryption key with `keystream.bin`) |
| `info.json` | SHA-256 of the plain image, initial conditions, checks |
| `MANIFEST.sha256` | checksums of all files: `sha256sum -c MANIFEST.sha256` |

Regenerate or verify (from `cryptolmap_sim`):

```bash
python3 analysis/save_reference_ciphers.py           # recompute and rewrite this folder
python3 analysis/save_reference_ciphers.py --check   # verify checksums, recompute, decrypt
```
