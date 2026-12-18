# Build guided pilot media

From the repository root on an isolated builder with git, Bash, curl, sha256sum, gzip, tar and xorriso, run
```sh
git status --short
git rev-parse HEAD
iso-builder/build-iso.sh
```
Check out the reviewed revision first. The script reads the payload from HEAD, checks the pinned Ubuntu server ISO against the upstream digest, preserves the boot catalog, and records the embedded revision. BB_KIOSK_CACHE selects a local cache. Output in iso-builder/dist is **unsigned**. The manual CI job creates internal test artifacts only. No external bootstrap is executed. Installation still requires networking for packages including the XtraDeb Chromium build.

## Independent verification

Use an isolated release machine with a separately controlled RSA signing key. Never put secrets in images, repository files or shared CI. After exact-revision tests and independent release approval, sign the ISO itself with OpenSSL. Supply the public key to district IT through an independent trusted channel.

```sh
openssl dgst -sha256 -sign "$PRIVATE_KEY" -out "$ISO.sig" "$ISO"
openssl dgst -sha256 -verify "$TRUSTED_PUBLIC_KEY" -signature "$ISO.sig" "$ISO"
sha256sum "$ISO"
```

Reject failed verification or a digest that differs from the approved release manifest. This detached signature does not substitute for firmware Secure Boot tests.

## Release gates

- Boot the exact build in an isolated x86-64 VM with a blank disposable disk. Test the cancel path, storage review, offline error, successful package installation, removal of media, reboot and local wizard. Never attach a physical drive. Exercise BIOS and UEFI separately.
- Require a real boot on a spare player and verify graphics, touch, wired and wireless networking, sleep/wake, offline content and synthetic takeover. Exercise both license entry and a synthetic campus approval. Test update rollback.
- Check SSH and its socket remain masked. Confirm no reusable credentials. Confirm the release digest and revision and approve a narrow pilot before broader distribution.
- Existing players use the supervised deployment bridge. Do not change the backend fleet pin to distribute this installer.
