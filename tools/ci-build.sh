#!/bin/bash
# Builds the catalogue inside an Arch Linux container (the Catalog workflow runs it):
#   docker run --rm -v "$PWD:/work" -w /work archlinux:latest bash tools/ci-build.sh
# Uses the AppStream data and the sync databases of the day, so the catalogue matches what
# pacman installs. Writes out/catalog.json and out/icon-<app>.png.
set -euo pipefail

# multilib holds Steam and the 32-bit libraries of games; Arch leaves it off by default.
# The container's pacman.conf may not carry the commented section, so add it when missing.
sed -i '/^#\[multilib\]/,/^#Include/ s/^#//' /etc/pacman.conf
grep -q '^\[multilib\]' /etc/pacman.conf || printf '\n[multilib]\nInclude = /etc/pacman.d/mirrorlist\n' >> /etc/pacman.conf
pacman -Syu --noconfirm --needed archlinux-appstream-data libjxl python >/dev/null

python3 -I tools/test_build_catalog.py
rm -rf out
python3 -I tools/build-catalog.py --appstream /usr/share/swcatalog --sync /var/lib/pacman/sync --out out
echo "AppStream data: $(pacman -Q archlinux-appstream-data)"
du -sh out
