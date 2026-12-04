#!/usr/bin/env bash
# Tools of the Cortex-A53 timing estimate (board_exact/scripts/ps_timing.sh), installed
# into cryptolmap_sim/.tools without root:
#   .tools/qemu-plugins/   QEMU 9.2.4 user mode (aarch64) with TCG plugin support
#                          (the QEMU of get_tools.sh is static and cannot load plugins)
#   .tools/llvm/           LLVM 18 tools from conda-forge (llvm-mca with the in-order
#                          Cortex-A53 model; needs LLVM >= 13), installed with micromamba
# Needs: curl, a C compiler, glib-2.0 development files, python3 (with the tomli
# package if older than 3.11, for the configure script of QEMU), ninja.
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/env.sh"
mkdir -p "$TOOLS/src"
QEMU_VER=9.2.4

if [ ! -x "$TOOLS/qemu-plugins/bin/qemu-aarch64" ]; then
  echo "[get_timing_tools] QEMU $QEMU_VER with plugins"
  cd "$TOOLS/src"
  [ -d "qemu-$QEMU_VER" ] || { curl -sSLO "https://download.qemu.org/qemu-$QEMU_VER.tar.xz"; tar xf "qemu-$QEMU_VER.tar.xz"; }
  cd "qemu-$QEMU_VER"
  ./configure --target-list=aarch64-linux-user --enable-plugins --disable-system --disable-docs \
              --disable-werror > "$TOOLS/src/qemu-configure.log" 2>&1
  (cd build && ninja qemu-aarch64) > "$TOOLS/src/qemu-build.log" 2>&1
  mkdir -p "$TOOLS/qemu-plugins/bin" "$TOOLS/qemu-plugins/include"
  cp build/qemu-aarch64 "$TOOLS/qemu-plugins/bin/"
  cp include/qemu/qemu-plugin.h "$TOOLS/qemu-plugins/include/"
fi

if [ ! -x "$TOOLS/llvm/bin/llvm-mca" ]; then
  echo "[get_timing_tools] llvm-mca (LLVM 18, conda-forge)"
  cd "$TOOLS"
  [ -x bin/micromamba ] || curl -sSL https://micro.mamba.pm/api/micromamba/linux-64/latest | tar xj bin/micromamba
  MAMBA_ROOT_PREFIX="$TOOLS/mamba" bin/micromamba create -y -q -p "$TOOLS/llvm" -c conda-forge llvm-tools=18 > "$TOOLS/mamba.log" 2>&1
fi

"$TOOLS/qemu-plugins/bin/qemu-aarch64" --version | head -1
"$TOOLS/llvm/bin/llvm-mca" --version | grep "LLVM version"
