# Sourced by the board_exact scripts: locates tools and source trees.
# Every location can be overridden from the environment.

BE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"   # cryptolmap_sim/board_exact
SIM_ROOT="$(cd "$BE_ROOT/.." && pwd)"                          # cryptolmap_sim
SUPER_ROOT="$(cd "$SIM_ROOT/.." && pwd)"                       # cryptolmap (superproject)
TOOLS="$SIM_ROOT/.tools"

# ARM application sources of the board (Vitis project sw/appcpp)
SW_SRC="${SW_SRC:-$SUPER_ROOT/sw/appcpp/src}"
# HLS repository (programmable logic)
HLS_ROOT="${HLS_ROOT:-$SUPER_ROOT/cryptolmap_hls}"

# aarch64-none-elf toolchain prefix: Vitis first, then the one from get_tools.sh
if [ -z "${AARCH64_PREFIX:-}" ]; then
  for d in "${XILINX_VITIS:-/nonexistent}/gnu/aarch64/lin/aarch64-none" \
           "$TOOLS"/arm-gnu-toolchain-*-aarch64-none-elf; do
    if [ -x "$d/bin/aarch64-none-elf-g++" ]; then AARCH64_PREFIX="$d/bin/aarch64-none-elf-"; break; fi
  done
fi

# qemu user-mode emulator
if [ -z "${QEMU_AARCH64:-}" ]; then
  QEMU_AARCH64="$(command -v qemu-aarch64 || command -v qemu-aarch64-static || true)"
  [ -z "$QEMU_AARCH64" ] && [ -x "$TOOLS/qemu/usr/bin/qemu-aarch64-static" ] && QEMU_AARCH64="$TOOLS/qemu/usr/bin/qemu-aarch64-static"
fi

# Optimization level of the ARM build (-O0 = Vitis "Debug" configuration)
PS_OPT="${PS_OPT:--O0}"

be_require_arm_tools() {
  if [ -z "${AARCH64_PREFIX:-}" ] || [ -z "${QEMU_AARCH64:-}" ]; then
    echo "ERROR: aarch64-none-elf toolchain or qemu-aarch64 not found." >&2
    echo "       run board_exact/scripts/get_tools.sh (or set AARCH64_PREFIX / QEMU_AARCH64)" >&2
    exit 1
  fi
  [ -f "$SW_SRC/encrypto.cpp" ] || { echo "ERROR: board sources not found in $SW_SRC (set SW_SRC)" >&2; exit 1; }
}
