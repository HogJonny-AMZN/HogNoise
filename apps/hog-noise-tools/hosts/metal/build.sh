#!/usr/bin/env sh
# HogNoise tools: build metal_host, the Metal host harness, with clang++ under ARC against Metal and Foundation (macOS,
# Xcode's command line tools). The binary is gitignored.
set -eu
here=$(dirname "$0")
clang++ -std=c++17 -fobjc-arc -O2 -Wall -Wextra -Werror -o "$here/metal_host" "$here/metal_host.mm" \
  -framework Metal -framework Foundation
