# BlueBird Kiosk OS

Dedicated school players for Legacy Wall and Beacon Board. The guided installer pilot for Intel and AMD x86-64 uses Ubuntu 24.04 LTS with Sway, Chromium and a local setup app. The optional QR workflow requires a matching server pilot. The installed player also supports manual kiosk license entry.

- [Install and pair a new player](docs/INSTALL.md)
- [Build and verify pilot media](iso-builder/README.md)
- [On-site administrator tools](docs/ADMIN.md)
- [Supervised updates for existing players](docs/STAGED_UPDATES.md)
- [Offline recovery](docs/OFFLINE_RECOVERY.md)

The image builder embeds a committed setup payload. The guided USB flow asks for the network, target disk and individual local account, then prompts before erasing. The BlueBird wizard links an unused campus license and sets a local PIN. SSH is masked. There is no automatic release, remote enrollment or change to the public fleet version.

The old live-build tree provides packaged resources under build/live-build/config/includes.chroot. Treat older installer media and bootstrap URLs as retired for this pilot. Do not install on assigned players or distribute unsigned candidates.
