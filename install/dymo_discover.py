"""Create only local, unshared USB LabelWriter queues. Run as root via systemd."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import unquote, urlsplit

STATE = Path("/run/bluebird-dymo/printers.json")
# Queue names and driver IDs are never supplied by the web application.
MODELS = {
    "330": "lw330", "330 Turbo": "lw330t",
    "400": "lw400", "400 Turbo": "lw400t",
    "450": "lw450", "450 Turbo": "lw450t",
    "450 Twin Turbo": "lw450tt", "4XL": "lw4xl",
}


def identify(uri):
    if not re.fullmatch(r"usb://[A-Za-z0-9%./_?=&:+-]{1,400}", uri):
        return None
    parsed = urlsplit(uri)
    if parsed.netloc.lower() != "dymo":
        return None
    name = unquote(parsed.path).strip("/ ").lower().removeprefix("dymo ")
    for model, ppd in MODELS.items():
        if name.replace(" ", "") == ("labelwriter" + model).lower().replace(" ", ""):
            queue = "BB-DYMO-" + hashlib.sha256(uri.encode()).hexdigest()[:12]
            return queue, "DYMO LabelWriter " + model, ppd
    return None


def run(*argv):
    return subprocess.check_output(argv, text=True, timeout=12, env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/bin"})


def discover():
    devices = []
    unsupported = False
    # Only invoke USB discovery when a DYMO is attached. No network discovery.
    if any(p.read_text().strip().lower() == "0922" for p in Path("/sys/bus/usb/devices").glob("*/idVendor")):
        for row in run("/usr/lib/cups/backend/usb").splitlines():
            parts = row.split()
            if len(parts) < 2 or parts[0] != "direct" or not parts[1].lower().startswith("usb://dymo/"):
                continue
            uri = parts[1]
            match = identify(uri)
            if not match:
                unsupported = True
                continue
            queue, name, ppd = match
            # A queue is provisioned once. Do not re-enable a paused or broken queue.
            if not Path("/etc/cups/ppd", queue + ".ppd").is_file():
                run("/usr/sbin/lpadmin", "-p", queue, "-E", "-v", uri, "-m",
                    "dymo:0/cups/model/" + ppd + ".ppd", "-o", "printer-is-shared=false",
                    "-o", "printer-error-policy=abort-job")
            devices.append({"queue": queue, "name": name})
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"devices": devices, "unsupported": unsupported}))
    os.replace(tmp, STATE)


if __name__ == "__main__":
    discover()
