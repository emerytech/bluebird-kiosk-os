# Staged kiosk application updates

This is an opt-in pilot for scheduled Legacy Wall and Beacon Board displays. Keep the legacy fleet version and backend submodule pin unchanged. Older clients can run the full installer when that version changes. The new installer refuses configured systems, but that guard cannot change an installer already on a device.

## Release procedure

1. Review the application and the separate root-owned bridge. Require green CI for the exact revision. Rehearse on an isolated Debian 12 or Ubuntu 24.04 test machine with systemd, Sway and a non-production backend before approving any assigned display. Verify sleep, touch wake, takeover, offline boot, natural Chromium relaunch and rollback. Retain the old service files, launcher, app and device configuration for supervised recovery. Do not use the fleet update or reboot button to enroll devices.
2. Build on a trusted workstation with `python3 install/rollout/bundle.py <reviewed-commit> <new-file.zip>`. Record the returned revision, SHA-256 and byte count together. Verify reproducibility and independently approve those bytes. Serve only the app ZIP over direct HTTPS with Content-Length. The policy digest is the trust anchor. Never obtain approval from the same unauthenticated release feed. The Git revision is informational. There is no signing service or automatic fleet enrollment.
3. An existing test device needs a one-time supervised bridge installation from a verified, root-controlled checkout. During an approved quiet window ensure both the old update timer and service are inactive. Never interrupt a running installation. Review local systemd overrides and confirm the launcher, Python 3.11+, dependencies and scheduler match. Run `bash install/rollout/bridge.sh --maintenance` as root on that test device only. The bridge checks the scheduled sleep state and incident response, keeps the baseline and installs the new timer and service overrides. The fresh installer has a separate path for unconfigured devices. The ISO build is outside this pilot.
4. With no policy the device stays held. Select a single device by the SHA-256 of the UTF-8 school slug, one zero byte and the persisted device ID. Install a root-owned mode 0600 policy atomically at `/etc/bluebird-rollout.json` via a trusted management channel. Start with stage and inspect the staged digest locally. Separately authorize activate with the same digest and device, a short expiry and a window entirely inside the scheduled sleep period. Allow generous time before wake. The updater reserves five minutes before both window close and policy expiry to allow time for rollback. It rechecks this margin after cache preparation. Leave all other devices held.
5. Verify the active digest, service stability, cache, queued events, heartbeat and next scheduled wake before expanding one device at a time. Stop at the first anomaly. Never change assignments, disable takeover, force sleep or extend a window to push a release through.

This intentionally invalid example cannot activate a device. Use the real build output and Unix expiry seconds only after approval.

```json
{
  "action": "stage",
  "url": "https://example.invalid/releases/kiosk.zip",
  "revision": "<40 lowercase hex>",
  "sha256": "<64 lowercase hex>",
  "bytes": 0,
  "device_sha256": "<64 lowercase hex>",
  "zone": "America/Chicago",
  "start": "01:00",
  "end": "03:00",
  "expires": 0
}
```

## Behavior and recovery

- The timer checks roughly every five minutes. A manual check uses the same policy and lock. Staging may occur while the display is awake. There is an 8 MiB package limit, 1 GiB reserve plus preparation space and a 12-archive stop for operator review. No old releases are automatically pruned.
- The controller validates the ZIP, checks the current server and sync service, and imports the candidate as the kiosk user. Activation requires fresh scheduled-off state for this boot, every Sway output asleep, no wake override and fresh cloud confirmation of no active incident. Missing or stale evidence, unsupported modes and printer hosts prevent activation. It rechecks before pausing sync and again after cache preparation. Always-on screens stay held for separate maintenance planning.
- Only local admin and sync services restart at activation. They can be briefly unavailable. The browser and compositor keep running. Launcher and extension changes wait for the next natural launch. The heartbeat picks up new status reporting at its next normal start. There is no guarantee of uninterrupted physical display or takeover during a service transition.
- Inspect `/opt/bluebird-rollout/status.json`, the local System panel and service logs. A healthy release needs three stable checks. A failed start restores the prior application when safe and quarantines the failed digest. A crash leaves a journal for the next check. A recovery pending state requires attention and waits for a safe period in the saved window. Never remove the journal, force a service restart or bypass the gates.
- Removing the policy holds new actions. It does not cancel recovery, revert a successful install or rewind shared cache data. Cache upgrades must remain backward compatible. Authoritative withdrawals must stay withdrawn. If rollback cannot recover, isolate the pilot from further updates and investigate under supervised maintenance.
