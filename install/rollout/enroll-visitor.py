"""One-time local Visitor enrollment. Run with sudo from a verified installer directory."""
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import controller as ctl
import device
import visitor

MANAGER = Path("/opt/bluebird-visitor-updater")
DROP = Path("/etc/systemd/system/bluebird-update.service.d/95-visitor.conf")
FILES = ("controller.py", "visitor.py", "rollout-check.py", "device.py")


def enroll(identity):
    ctl.require(os.geteuid() == 0 and re.fullmatch("[0-9a-f]{64}", identity), "check sudo and identity")
    os.umask(0o022)
    root = ctl.ROOT
    key = (HERE / "visitor.pub").read_bytes()
    ctl.require(not ctl.POLICY.exists() and not (root / "transaction.json").exists(), "local rollout busy")
    ctl.require(not Path("/run/bluebird-30327").exists(), "reboot to remove the temporary print test")
    ctl.require(os.readlink(root / "current") == "baseline", "existing slot")
    ctl.require(not any(f.exists() for f in (visitor.KEY, DROP, MANAGER)), "already enrolled or incomplete")
    device.BIN = Path("/opt/bluebird-kiosk/bin")
    system = device.Device()
    ctl.require(system.identity() == identity, "unexpected device")
    ctl.require((root / "baseline").resolve() == Path("/opt/bluebird-kiosk/src"),
                "unexpected baseline")
    info = json.loads((HERE / "current.json").read_bytes())
    now = int(time.time())
    p = visitor.verify(dict(**info, expires=now + 1800, device_sha256=identity, action="activate"),
                       key, {"sequence": 0}, now)
    archive = HERE / (p["sha256"] + ".zip")
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        ctl.require(os.readlink(root / "current") == "baseline" and not ctl.POLICY.exists()
                    and not (root / "transaction.json").exists(), "local rollout changed")
        ctl.stage(root, p, lambda _: [archive.read_bytes()])
        MANAGER.mkdir(mode=0o755)
        try:
            for filename in FILES:
                shutil.copyfile(HERE / filename, MANAGER / filename)
            device.BIN = MANAGER
            system.managed = True
            (root / "visitor.lock").touch(mode=0o644)
            ctl.require(system.safe(), "wait for alert clearance, Visitor assignment and backend availability")
            DROP.parent.mkdir(exist_ok=True)
            DROP.write_text("[Service]\nExecStart=\nExecStart=/usr/bin/python3 -IB -c "
                            "\"import sys;sys.path.insert(0,'/opt/bluebird-visitor-updater');"
                            "import device;sys.exit(device.main())\"\n")
            visitor.KEY.write_bytes(key)
            device.unit("daemon-reload")
            result = ctl.transaction(root, system, lambda: p, lambda _: [archive.read_bytes()], time.time)
            ctl.require(result == "installed", result)
        except BaseException:
            if os.readlink(root / "current") == "baseline" and not (root / "transaction.json").exists():
                visitor.KEY.unlink(missing_ok=True)
                DROP.unlink(missing_ok=True)
                shutil.rmtree(MANAGER)
                device.unit("daemon-reload")
            raise
    device.unit("enable", "--now", "bluebird-update.timer")
    print("Visitor updates enabled. Installed", p["sha256"][:10])


if __name__ == "__main__":
    enroll(sys.argv[1])
