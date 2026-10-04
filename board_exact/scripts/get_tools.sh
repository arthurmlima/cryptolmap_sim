#!/usr/bin/env bash
# Download the tools needed to run the ARM (PS) part of the board-exact model
# when they are not already installed. Nothing is installed system-wide:
# everything goes to cryptolmap_sim/.tools (git-ignored).
#
#   * Arm GNU Toolchain 12.2.Rel1, aarch64-none-elf (GCC 12.2 + newlib 4.2),
#     the same compiler generation as the Vitis 2023.1 bare-metal A53 toolchain.
#     Skipped if Vitis provides aarch64-none-elf-g++ ($XILINX_VITIS/gnu/aarch64).
#   * qemu-aarch64 user-mode emulator (Ubuntu/Debian package qemu-user-static,
#     extracted locally with dpkg -x). Skipped if qemu-aarch64 is in PATH.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLS="$(cd "$HERE/../.." && pwd)/.tools"
mkdir -p "$TOOLS"
cd "$TOOLS"

ARM_VER="12.2.rel1"
ARM_DIR="arm-gnu-toolchain-${ARM_VER}-x86_64-aarch64-none-elf"
ARM_URL="https://developer.arm.com/-/media/Files/downloads/gnu/${ARM_VER}/binrel/${ARM_DIR}.tar.xz"

if [ -n "${XILINX_VITIS:-}" ] && [ -x "$XILINX_VITIS/gnu/aarch64/lin/aarch64-none/bin/aarch64-none-elf-g++" ]; then
  echo "[get_tools] using Vitis aarch64-none-elf toolchain from $XILINX_VITIS"
elif [ -x "$ARM_DIR/bin/aarch64-none-elf-g++" ]; then
  echo "[get_tools] Arm GNU toolchain already present: $TOOLS/$ARM_DIR"
else
  echo "[get_tools] downloading $ARM_URL (~120 MB)"
  curl -fL -o "${ARM_DIR}.tar.xz" "$ARM_URL"
  tar xf "${ARM_DIR}.tar.xz"
  rm -f "${ARM_DIR}.tar.xz"
fi

if command -v qemu-aarch64 >/dev/null 2>&1 || command -v qemu-aarch64-static >/dev/null 2>&1; then
  echo "[get_tools] qemu-aarch64 found in PATH"
elif [ -x qemu/usr/bin/qemu-aarch64-static ]; then
  echo "[get_tools] qemu-aarch64-static already present: $TOOLS/qemu"
else
  command -v apt-get >/dev/null 2>&1 || {
    echo "ERROR: install qemu-user (qemu-aarch64) with your package manager" >&2; exit 1; }
  echo "[get_tools] downloading qemu-user-static (apt-get download, no root needed)"
  apt-get download qemu-user-static
  dpkg -x qemu-user-static_*.deb qemu
  rm -f qemu-user-static_*.deb
fi
echo "[get_tools] done"
