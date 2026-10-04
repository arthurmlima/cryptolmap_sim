#!/usr/bin/env bash
# Cortex-A53 timing estimate of the ARM part of the cryptosystem for one image.
#
#   board_exact/scripts/ps_timing.sh <image> [out_dir]     image: plane baboon couple gray lake tank
#
# Runs board_exact/timing/ps_timing.cpp (the work of sw/appcpp/src/helloworld.cpp
# between its timer marks, with the board source encrypto.cpp, the application's
# compiler, flags and C library) under QEMU with the profiling plugin
# board_exact/timing/ps_profile.c, checks that it reproduces the reference cipher
# image (reference_ciphers/<image>/cipher.raw), and converts the profile into
# Cortex-A53 cycles with board_exact/timing/a53_cycles.py (llvm-mca).
#
# Output: <out_dir>/<image>/{profile.txt,a53.json}   (default out_dir: results/timing)
# PS_OPT: optimization level of the ARM code (default -O0, as sw/build_sw.sh).
# Tools: board_exact/scripts/get_tools.sh and board_exact/scripts/get_timing_tools.sh.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
be_require_arm_tools
[ $# -ge 1 ] || { sed -n '2,15p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; exit 1; }
IMG="$1"
OUT="$(mkdir -p "${2:-$SIM_ROOT/results/timing}/$IMG" && cd "${2:-$SIM_ROOT/results/timing}/$IMG" && pwd)"
REF="$SIM_ROOT/reference_ciphers/$IMG"
TQ="$TOOLS/qemu-plugins"
[ -x "$TQ/bin/qemu-aarch64" ] && [ -x "$TOOLS/llvm/bin/llvm-mca" ] || "$BE_ROOT/scripts/get_timing_tools.sh"
[ -f "$REF/info.json" ] || { echo "ERROR: $REF not found (analysis/save_reference_ciphers.py)" >&2; exit 1; }

B="$BE_ROOT/build"
mkdir -p "$B"
OPT_TAG="${PS_OPT#-}"
ELF="$B/ps_timing_$OPT_TAG.elf"
gcc -shared -fPIC -O2 -Wall $(pkg-config --cflags glib-2.0) -I "$TQ/include" \
    "$BE_ROOT/timing/ps_profile.c" -o "$B/libps_profile.so"
"${AARCH64_PREFIX}g++" $PS_OPT -g --specs=rdimon.specs -I "$SW_SRC" -I "$BE_ROOT/ps/bsp_stubs" \
    "$BE_ROOT/timing/ps_timing.cpp" "$SW_SRC/encrypto.cpp" -o "$ELF"
MARKER="0x$("${AARCH64_PREFIX}nm" "$ELF" | awk '$3 == "ps_phase_mark" {print $1}')"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
python3 - "$SIM_ROOT" "$IMG" "$REF" "$WORK" <<'EOF'
import json, sys
from pathlib import Path
sim, img, ref, work = sys.argv[1], sys.argv[2], Path(sys.argv[3]), Path(sys.argv[4])
sys.path.insert(0, f"{sim}/analysis")
import cryptolmap as cl
cl.load_image(img).astype("uint8").tofile(work / "plain.raw")
info = json.loads((ref / "info.json").read_text())
(work / "m_perm.txt").write_text(f"m_perm_hex {info['m_perm_register']}\n")
(work / "keystream.bin").write_bytes((ref / "keystream.bin").read_bytes())
EOF
(cd "$WORK" && "$TQ/bin/qemu-aarch64" -plugin "$B/libps_profile.so,marker=$MARKER,out=$OUT/profile.txt" "$ELF" > /dev/null)
cmp -s "$WORK/cipher.raw" "$REF/cipher.raw" || { echo "ERROR: $IMG: the timing harness does not reproduce the reference cipher" >&2; exit 1; }
python3 "$BE_ROOT/timing/a53_cycles.py" "$ELF" "$OUT/profile.txt" --json "$OUT/a53.json"
