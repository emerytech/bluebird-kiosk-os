# Visitor kiosk application updates

The Visitor channel is opt-in. It uses the existing outbound license, command queue and service slots. The OS installer, updater, CUPS driver and system packages stay under local administrator control. The Beacon and Legacy rollout policy is separate. Keep the fleet kiosk-os submodule and legacy version endpoint unchanged.

## Prepare a release

On an offline signing workstation use a protected Ed25519 PEM key outside either repository and outside the publishing directory. Back it up securely. One public key is installed locally during enrollment. Do not distribute the private key. Run the following from the kiosk repository with Python 3.12 and cryptography installed, using a reviewed commit and increasing sequence.

    python3 install/rollout/sign-visitor.py COMMIT SEQUENCE PRIVATE_PEM OUTPUT

Publish only visitor.pub, the digest-named ZIP, then current.json last, using atomic renames. Set BLUEBIRD_VISITOR_RELEASE_DIR on the BlueBird backend to this read-only directory. Deploy the matching backend before enrollment. Keep expired releases outside the served directory. Delivering a different digest requires another operator action. A higher sequence must identify a new build. To restore previous source after a successful update, sign a new build containing the revert and a higher sequence.

## First local installation

Use Ubuntu 24.04 with the DYMO pilot's existing slot bridge, Python cryptography and a working Visitor license. This step requires a supervised, quiet front desk with no ongoing print job. Reboot first to clear a temporary test overlay. Verify the installer archive against its independently supplied SHA-256 before running it as administrator. It contains the three public release files and the matching controller.py, device.py, rollout-check.py, visitor.py and enroll-visitor.py from install/rollout. Copy to a root-owned directory. The device fingerprint comes from the existing local rollout-check.py identity command run as bluebird-kiosk.

    sudo python3 -IB enroll-visitor.py DEVICE_SHA256

The installer checks the device, baseline, package signature, disk space and alert clearance. It adds a dedicated systemd override, installs the application into a separate slot and restarts the app, sync and heartbeat services. It preserves the current OS and enrollment. A failed switch attempts restoration using the transaction journal. If recovery is pending, check connectivity, alert clearance and journalctl -u bluebird-update.service. Never remove the journal manually.

## Subsequent releases

In Super Admin open Kiosks and select the Visitor device. Check its last report, then choose Download only or Install update. Installation can download automatically. Choose a quiet time. The device checks the signed release and tenant-bound assignment again before switching. The 30-minute approval expires even if the device is offline. Cancel pending withdraws an unconsumed assignment. It cannot undo a completed switch. A command marked done only means the updater was triggered. Check the reported digest and a fresh heartbeat. The dashboard reports the application digest separately from the OS version.

If the device is printing or serving a local check-in, an activation defers. During activation local check-ins may need a retry. The updater checks for active alerts and takeover tests, retries with the existing timer, and rolls back on failed service checks. No remote shell, arbitrary download URL or inbound port is required. The browser session stays open. A display launcher change takes effect at the next normal browser start.
