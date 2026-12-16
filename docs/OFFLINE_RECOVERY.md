# Offline signage recovery

This change belongs on top of the native media cache work in kiosk draft 51.
It does not change the BlueBird server pin, assignments, retention or school data.

## Legacy Wall

* Upgrade a previously enrolled kiosk while connected. The installer runs a
  preflight as the kiosk user before copying new runtime files. It requires a
  full licensed publication snapshot and verifies legacy originals with a
  locally computed SHA-256, matching server revision and variant. A failed
  preflight stops the installation. Retry while connected. Pending work is
  recorded in SQLite and queued events are left alone. Withdrawn cached files
  are reconciled during preflight even if later downloads fail.
* The local slideshow polls its **local** inventory every two seconds. Cloud
  reconciliation still depends on a successful sync tick. It can show the
  current thumbnail while an original is unavailable. Removed revisions leave
  the rotation on the next inventory read. Broken slides are skipped.
* An existing cache without verified versions cannot be safely upgraded in
  isolation. Do not manually replace the running files or mark old blobs valid.

## Beacon Board

* Start an assigned BlueBird signage display once while online. The launcher
  opens a loopback page keyed by its configured display URL. It checks for the
  cloud shell, extracts the display timezone and returns to the normal armed
  cloud page. The local renderer uses only projected public data. External
  casts, visitor check-in and explicit URLs bypass this recovery path.
* The admin process refreshes published snapshots about once a minute. Each
  snapshot is scoped to the configured school, device and display. The local
  screen checks it every three seconds and retries the cloud every five seconds
  after each attempt. It holds the local display during a reported incident.
  No incident state or temporary announcements from state.json are saved.
* Offline content includes board announcements, clocks, local school images
  and image slideshows. Live feeds, video, external assets, embedded content
  and interactive widgets need connectivity. Layout styling is simplified.
  Only the last cached layout is available. A schedule change to another
  layout waits for a matching snapshot, and night mode blanks the board.
* The separate Beacon limit is four displays, 16 MiB per snapshot, up to
  32 pages and 24 images per display, with a 1 GiB free space floor. One
  temporary file may exist during replacement. The maximum snapshot age is
  24 hours. Authoritative withdrawal or loss of assignment blocks playback.
  A disconnected device cannot discover a remote change until it reconnects.

## Acceptance before rollout

Use only an unassigned lab device and synthetic content. Rehearse the pinned
client upgrade, kiosk service restart and a power cycle without WAN. Confirm
the wall rotates and the board opens with a new browser profile. Restore WAN
after withdrawing and replacing test content, verify the fresh board, then
repeat offline. Check independent outputs, time windows, disk pressure and
the actual Chromium extension. Validate takeover with a local simulated poll
response only. Keep the production pin and live display assignments unchanged
until device acceptance and separate approval.

## Media checks during reconnect

A published Beacon layout can outlast an individual library image. Refresh
checks each referenced cached image against the public media route with a
one-byte range request. A denial drops it. A temporary failure can reuse the
old snapshot only within its original lifetime. The kiosk never follows a
media redirect or sends a license on these public reads.

The kiosk PR workflow runs the control-plane suite in a disposable directory
with Python network sockets disabled. The virtual browser exercise and the
physical acceptance steps above are separate from that workflow.
