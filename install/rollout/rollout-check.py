"""Run as bluebird-kiosk only. Never start heartbeat, print, sync or browser threads."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

DATA = Path("/var/lib/bluebird-kiosk")


def read_fresh(path):
    if not 0 <= time.time() - path.stat().st_mtime <= 120:
        return {}
    return json.loads(path.read_text())


def all_asleep(outputs):
    if not isinstance(outputs, list) or not outputs:
        return False
    for output in outputs:
        if not isinstance(output, dict):
            return False
        flags = [output[key] for key in ("power", "dpms") if key in output]
        if not flags or any(flag is not False for flag in flags):
            return False
    return True


def asleep():
    power = read_fresh(DATA / "power_state.json")
    applied = power.get("applied", {})
    if not (power.get("display_on") is False and power.get("scheduled_off") is True
            and power.get("reason") == "schedule" and applied.get("dpms") == "off"
            and applied.get("boot") == Path("/proc/sys/kernel/random/boot_id").read_text().strip()):
        return False
    wake = DATA / "wake_override.json"
    if wake.exists() and json.loads(wake.read_text())["wake_until"] >= time.time():
        return False
    sockets = list(Path(f"/run/user/{os.getuid()}").glob("sway-ipc.*.sock"))
    if len(sockets) != 1 or str(sockets[0]) != applied.get("sock"):
        return False
    outputs = json.loads(subprocess.check_output(
        ["/usr/bin/swaymsg", "-s", str(sockets[0]), "-r", "-t", "get_outputs"], timeout=3))
    return all_asleep(outputs)


def request_update(config, item):
    import requests
    import re
    cfg = config.read_config()
    base = cfg["BLUEBIRD_BACKEND"].rstrip("/")
    token = config.read_license_token()
    if not token or base not in ("https://bluebirdalerts.com", "https://bluebird-alerts.com"):
        raise ValueError("unavailable")
    if cfg.get("DISPLAY_MODE") != "visitor":
        raise ValueError("wrong mode")
    path = "/api/public/kiosk/visitor-update"
    limit = 4096
    if item != "assignment":
        if not re.fullmatch("[0-9a-f]{64}", item):
            raise ValueError("digest")
        path += "/" + item + ".zip"
        limit = 8 * 1024**2
    with requests.Session() as session:
        session.trust_env = False
        with session.get(base + path, headers={"Authorization": "Bearer " + token, "Accept-Encoding": "identity"},
                         timeout=15, stream=True, allow_redirects=False) as response:
            if response.status_code != 200 or response.headers.get("Content-Encoding"):
                raise ValueError("no response")
            body = response.raw.read(limit + 1)
            if not 0 < len(body) <= limit:
                raise ValueError("response length")
            sys.stdout.buffer.write(body)


def quiet(config, visitor=False):
    import requests
    cfg = config.read_config()
    base = cfg["BLUEBIRD_BACKEND"].rstrip("/")
    token = config.read_license_token()
    if (not token or base not in ("https://bluebirdalerts.com", "https://bluebird-alerts.com")
            or cfg.get("DISPLAY_MODE") not in (("visitor",) if visitor else ("legacy_wall", "signage"))
            or cfg.get("PRINT_AGENT_ENABLED", "").lower() not in ("", "0", "false", "no")
            or cfg.get("KIOSK_URL") or (not visitor and not asleep())):
        return False
    with requests.Session() as session:
        session.trust_env = False
        path = "/api/public/kiosk/visitor-update/clear" if visitor else "/api/public/kiosk/active-incident"
        response = session.get(base + path,
                               headers={"Authorization": "Bearer " + token, "Cache-Control": "no-cache"},
                               timeout=4, allow_redirects=False)
        if response.status_code != 200:
            return False
        data = response.json()
    stamp = datetime.fromisoformat(data["server_ts"])
    return (data.get("active") is False and data.get("is_active") is False
            and not data.get("degraded") and stamp.tzinfo is not None
            and abs(time.time() - stamp.timestamp()) < 15 and (visitor or asleep()))


def preview():
    with tempfile.TemporaryDirectory() as sandbox:
        os.environ.update(BLUEBIRD_LOCAL_CACHE_DB=sandbox + "/probe.db",
                          BLUEBIRD_KIOSK_CONF=sandbox + "/kiosk.conf",
                          BLUEBIRD_LICENSE_TOKEN=sandbox + "/license.token")
        from bluebird_kiosk import server
        from bluebird_kiosk.services import sync_client, upgrade_cache
        for name in ("legacy_wall.html", "beacon_offline.html", "admin.html"):
            server.templates.get_template(name)
        paths = {route.path for route in server.app.routes}
        if not {"/_health", "/legacy-wall", "/beacon-offline/{display}",
                "/legacy-wall/api/active-incident"} <= paths:
            raise ValueError("missing display route")


if __name__ == "__main__":
    if os.geteuid() == 0:
        raise SystemExit(1)
    if sys.argv[1] == "preview":
        sys.path.insert(0, sys.argv[2])
        preview()
    else:
        sys.path.insert(0, "/opt/bluebird-kiosk/src")
        from bluebird_kiosk import config
        if sys.argv[1] == "identity":
            cfg = config.read_config()
            if cfg["SCHOOL_SLUG"] and cfg["DEVICE_ID"] and config.is_configured():
                print(hashlib.sha256((cfg["SCHOOL_SLUG"] + "\0" + cfg["DEVICE_ID"]).encode()).hexdigest())
        elif sys.argv[1] == "request":
            request_update(config, sys.argv[2])
        elif sys.argv[1] in ("quiet", "visitor-quiet") and quiet(config, sys.argv[1] == "visitor-quiet"):
            print("quiet")
