#!/usr/bin/env bash
# Run the board-exact PS model in a directory that already holds plain.raw,
# m_perm.txt and keystream.bin (see ps/ps_main.cpp for the produced files).
#
#   board_exact/scripts/run_ps.sh <work_dir>
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
be_require_arm_tools
[ $# -eq 1 ] || { echo "usage: $0 <work_dir>" >&2; exit 1; }

ELF="$BE_ROOT/build/ps_model.elf"
[ -x "$ELF" ] || "$BE_ROOT/scripts/build_ps.sh"
cd "$1"
"$QEMU_AARCH64" "$ELF"
