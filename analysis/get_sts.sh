#!/usr/bin/env bash
# Download and build the NIST SP 800-22 Statistical Test Suite (sts-2.1.2)
# into cryptolmap_sim/.tools (git-ignored).
set -euo pipefail
TOOLS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/.tools"
mkdir -p "$TOOLS"
cd "$TOOLS"
if [ ! -x sts-2.1.2/sts-2.1.2/assess ]; then
  if [ ! -d sts-2.1.2 ]; then
    curl -fsSL -o sts.zip "https://csrc.nist.gov/CSRC/media/Projects/Random-Bit-Generation/documents/sts-2_1_2.zip"
    unzip -q sts.zip && rm sts.zip
  fi
  make -s -C sts-2.1.2/sts-2.1.2 2>/dev/null
fi
echo "NIST STS: $TOOLS/sts-2.1.2/sts-2.1.2/assess"
