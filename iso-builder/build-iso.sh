#!/usr/bin/env bash
# Only build from committed sources. Upstream hash from releases.ubuntu.com/24.04/SHA256SUMS.
set -euo pipefail
cd "$(dirname "$0")"
version=24.04.5
base="ubuntu-$version-live-server-amd64.iso"
digest=97f3d7ffb032c3eb3b23d2c8be9cc76e60c2c1f2c0146ba5ba9fe01cafae0fd8
cache="${BB_KIOSK_CACHE:-$HOME/.cache/bluebird-kiosk-os}"
mkdir -p "$cache" dist
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
if [[ ! -f "$cache/$base" ]]; then
  curl -fSL --proto '=https' --proto-redir '=https' "https://releases.ubuntu.com/24.04/$base" -o "$tmp/$base"
  mv "$tmp/$base" "$cache/$base"
fi
(cd "$cache" && echo "$digest  $base" | sha256sum -c -)
revision=$(git rev-parse HEAD)
out="bluebird-ubuntu-$version-${revision:0:10}.iso"
[[ ! -e "dist/$out" ]] || { echo "Build already exists" >&2; exit 1; }
mkdir "$tmp/bluebird"
echo "$revision" > "$tmp/bluebird/REVISION"
git -C .. archive --format=tar --prefix=kiosk-os/ HEAD apps build/live-build/config/includes.chroot install | gzip -n > "$tmp/bluebird/payload.tar.gz"
(cd "$tmp/bluebird" && sha256sum payload.tar.gz > payload.sha256)
git -C .. archive HEAD:iso-builder | tar -xf - -C "$tmp"
# Refresh Casper's file inventory for the replacement menu and embedded payload.
xorriso -osirrox on -indev "$cache/$base" -extract /md5sum.txt "$tmp/original.md5"
grep -vE '  \./(boot/grub/(grub.cfg|bluebird.png)|nocloud/.*|bluebird/.*)$' "$tmp/original.md5" > "$tmp/md5sum.txt"
(
  cd "$tmp"
  mkdir -p boot/grub
  cp grub.cfg boot/grub/grub.cfg
  cp boot.png boot/grub/bluebird.png
  cp -R autoinstall nocloud
  md5sum ./boot/grub/grub.cfg ./boot/grub/bluebird.png ./bluebird/* ./nocloud/* >> md5sum.txt
)
# Keep Ubuntu's BIOS + EFI boot catalog, no hand-computed offsets.
xorriso -indev "$cache/$base" -outdev "$tmp/$out" -boot_image any replay \
  -map "$tmp/md5sum.txt" /md5sum.txt \
  -map "$tmp/autoinstall" /nocloud -map "$tmp/bluebird" /bluebird \
  -map "$tmp/grub.cfg" /boot/grub/grub.cfg -map "$tmp/boot.png" /boot/grub/bluebird.png \
  -commit
mv "$tmp/$out" "dist/$out"
(cd dist && sha256sum "$out" > "$out.sha256")
echo "Internal candidate only. Verify in VM, then sign before distribution."
