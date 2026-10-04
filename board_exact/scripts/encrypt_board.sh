#!/usr/bin/env bash
# Encrypt one image exactly as the HW/SW board does.
#
#   board_exact/scripts/encrypt_board.sh [-p model|cosim] [-d delta] <image.raw> <out_dir>
#
#   PL (FPGA) stage, chosen with -p:
#     model  (default) Vitis HLS C-simulation executable of the kernel
#            (cryptolmap_hls/scripts/pl_model.sh). Validated against RTL
#            co-simulation, see cryptolmap_hls/results.
#     cosim  copy the RTL co-simulation outputs stored in
#            cryptolmap_hls/results/cosim/<name>/, where <name> is the image
#            file name without extension (benchmark images only).
#   -d delta add <delta> to the diffusion initial condition x0'' (key-sensitivity
#            test, e.g. -1e-14; -p model only).
#   PS (ARM) stage: board source sw/appcpp/src/encrypto.cpp compiled for
#   aarch64 with newlib and run under qemu-aarch64 (scripts/run_ps.sh).
#
# out_dir receives plain.raw, keystream.bin, m_perm.txt, permuted.raw,
# cipher.raw, pixel_position.bin and s1.bin.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"

PL=model
DELTA=0
while getopts "p:d:" opt; do
  case "$opt" in
    p) PL="$OPTARG" ;;
    d) DELTA="$OPTARG" ;;
    *) sed -n '2,19p' "$0"; exit 1 ;;
  esac
done
shift $((OPTIND - 1))
[ $# -eq 2 ] || { sed -n '2,19p' "$0"; exit 1; }
IMG="$1"
OUT="$2"
mkdir -p "$OUT"
cp "$IMG" "$OUT/plain.raw"

case "$PL" in
  model)
    "$HLS_ROOT/scripts/pl_model.sh" "$OUT/plain.raw" "$OUT" "$DELTA" > "$OUT/pl.log"
    ;;
  cosim)
    [ "$DELTA" = 0 ] || { echo "ERROR: -d needs -p model" >&2; exit 1; }
    name="$(basename "${IMG%.*}")"
    src="$HLS_ROOT/results/cosim/$name"
    [ -f "$src/keystream.bin" ] || { echo "ERROR: no co-simulation result in $src" >&2; exit 1; }
    cp "$src/keystream.bin" "$src/m_perm.txt" "$OUT/"
    ;;
  *) echo "ERROR: -p must be model or cosim" >&2; exit 1 ;;
esac

"$BE_ROOT/scripts/run_ps.sh" "$OUT" > "$OUT/ps.log"
