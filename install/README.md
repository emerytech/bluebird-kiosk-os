# Kiosk installation payload

The guided image embeds this installer under /opt/bluebird-setup/kiosk-os. Ubuntu runs it as root on the new target during installation. It installs browser, networking, display and application dependencies, writes the locked-down kiosk session and stages the rollout bridge. It masks SSH and disables automatic restarts by unattended upgrades.

Use the [guided media instructions](../docs/INSTALL.md) for fresh hardware. Do not pipe a downloaded script into a root shell, run this on a workstation, or use this payload to update a configured player. See [staged updates](../docs/STAGED_UPDATES.md) for the controlled maintenance procedure. A failed install requires reviewing the failure before a fresh attempt.
