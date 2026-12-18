#!/bin/bash
# ONE-TIME supervised installation from an independently verified checkout.
# Never invoke through the fleet tarball or the kiosk's existing check-update action.
set -euo pipefail
[[ $EUID == 0 ]] || exit 1
here=$(cd "$(dirname "$0")" && pwd)
inc="$here/../../build/live-build/config/includes.chroot"
base=/opt/bluebird-kiosk
slots=/opt/bluebird-rollout
[[ -d "$base/src/bluebird_kiosk" && -x "$base/bin/launch-kiosk-chromium" ]]
[[ ! -e /etc/bluebird-rollout.json && ! -e "$slots/transaction.json" ]] ||
  { echo 'Existing rollout policy or unfinished transaction. Stop for review.' >&2; exit 1; }
if [[ "${1:-}" == --fresh-install ]]; then
  [[ ! -e /etc/bluebird/configured ]] || exit 2
else
  [[ "${1:-}" == --maintenance ]] || exit 2
  # Enroll only while the panel is scheduled off and the cloud confirms all clear.
  probe=$(mktemp /opt/bluebird-probe-XXXXXXXX)
  trap 'rm -f "$probe"' EXIT
  install -m 0644 "$here/rollout-check.py" "$probe"
  [[ $(runuser -u bluebird-kiosk -- env -i PATH=/usr/bin:/bin /usr/bin/python3 -I "$probe" quiet) == quiet ]] || exit 5
  # Require the previous automatic installer to be stopped independently first.
  for unit in bluebird-update.timer bluebird-update.service; do
    [[ "$(systemctl show -p ActiveState --value "$unit")" == inactive ]] || exit 3
  done
fi
install -d -m 0755 "$slots"
exec 9>"$slots/lock"
flock -n 9
if [[ ! -L "$slots/current" ]]; then
  ln -s "$base/src" "$slots/baseline"
  ln -s baseline "$slots/current"
fi
[[ "$(readlink "$slots/current")" == baseline ]] || exit 4
install -m 0644 "$here"/{controller,device,rollout-check,visitor}.py "$base/bin/"
install -m 0755 "$here/run-slot" "$inc/opt/bluebird-kiosk/bin/bluebird-update" "$base/bin/"
install -m 0644 "$inc"/etc/systemd/system/bluebird-update.{timer,service} /etc/systemd/system/
# A running heartbeat is left alone. It picks up status reporting at its
# next natural service start, without an extra command or heartbeat.
for service in bluebird-admin bluebird-kiosk-sync bluebird-heartbeat; do
  dir="/etc/systemd/system/$service.service.d"
  install -d -m 0755 "$dir"
  args='bluebird_kiosk.services.sync_client'
  if [[ $service == bluebird-admin ]]; then
    args='bluebird_kiosk.server --bind 127.0.0.1 --port 7311'
  elif [[ $service == bluebird-heartbeat ]]; then
    args='bluebird_kiosk.services.heartbeat'
  fi
  printf '[Service]\nExecStart=\nExecStart=%s/bin/run-slot %s\n' "$base" "$args" > "$dir/90-rollout.conf"
done
# The original launcher is the fallback on an older install. Existing processes keep running.
launcher="$base/bin/launch-kiosk-chromium"
if ! grep -q '^# BlueBird slot selector$' "$launcher"; then
  install -m 0755 "$launcher" "$base/bin/launch-baseline"
  cat >"$base/bin/selector.new" <<'SELECT'
#!/bin/sh
# BlueBird slot selector
set -eu
slot=$(readlink -f /opt/bluebird-rollout/current)
if [ -x "$slot/launcher" ]; then
    exec "$slot/launcher" "$@"
fi
exec /opt/bluebird-kiosk/bin/launch-baseline "$@"
SELECT
  chmod 0755 "$base/bin/selector.new"
  mv -T "$base/bin/selector.new" "$launcher"
fi
systemctl daemon-reload
if [[ "${1:-}" == --maintenance ]]; then
  systemctl enable --now bluebird-update.timer
fi
