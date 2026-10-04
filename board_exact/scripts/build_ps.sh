#!/usr/bin/env bash
# Build the board-exact PS model (board_exact/build/ps_model.elf) from the
# unmodified ARM source sw/appcpp/src/encrypto.cpp. See board_exact/ps/ps_main.cpp.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
be_require_arm_tools

mkdir -p "$BE_ROOT/build"
OUT="$BE_ROOT/build/ps_model.elf"
"${AARCH64_PREFIX}g++" $PS_OPT -g --specs=rdimon.specs \
  -I "$SW_SRC" -I "$BE_ROOT/ps/bsp_stubs" \
  "$BE_ROOT/ps/ps_main.cpp" "$SW_SRC/encrypto.cpp" \
  -o "$OUT"
echo "[build_ps] $OUT  ($("${AARCH64_PREFIX}g++" --version | head -1), $PS_OPT)"
