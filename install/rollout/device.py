"""Linux adapter. All school-facing reads and candidate imports are unprivileged."""
import fcntl
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from controller import ROOT, POLICY, require, run, write
import visitor

SYNC = "bluebird-kiosk-sync.service"
ADMIN = "bluebird-admin.service"
BIN = Path(__file__).resolve().parent
DATA = Path("/var/lib/bluebird-kiosk")


def kiosk(*args, timeout=15, text=True):
    return subprocess.check_output(
        ["/usr/sbin/runuser", "-u", "bluebird-kiosk", "--", "/usr/bin/env", "-i",
         "PATH=/usr/bin:/bin", *map(str, args)], cwd="/", timeout=timeout,
        stderr=subprocess.DEVNULL, text=text)


def unit(verb, *names):
    subprocess.run(["/usr/bin/systemctl", verb, *names], check=True, timeout=45)


def health():
    conn = http.client.HTTPConnection("127.0.0.1", 7311, timeout=2)
    try:
        conn.request("GET", "/_health")
        response = conn.getresponse()
        return json.loads(response.read(4096)) if response.status == 200 else {}
    finally:
        conn.close()


class Device:
    managed = False
    activity = None

    def request(self, item):
        return kiosk("/usr/bin/python3", "-I", "-B", BIN / "rollout-check.py",
                     "request", item, timeout=45, text=False)

    def download(self, policy):
        yield self.request(policy["sha256"])

    def identity(self):
        return kiosk("/usr/bin/python3", "-I", BIN / "rollout-check.py", "identity").strip()

    def selected(self, policy):
        return self.identity() == policy["device_sha256"]

    def safe(self):
        try:
            clear = kiosk("/usr/bin/python3", "-I", BIN / "rollout-check.py",
                          "visitor-quiet" if self.managed else "quiet").strip() == "quiet"
            if clear and self.managed and self.activity is None:
                stream = (ROOT / "visitor.lock").open("rb")
                try:
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    stream.close()
                    return False
                self.activity = stream
            return clear
        except (OSError, subprocess.SubprocessError):
            return False

    def preview(self, dest):
        kiosk("/bin/bash", "-n", dest / "launcher")
        kiosk("/usr/bin/python3", "-I", "-B", BIN / "rollout-check.py", "preview", dest, timeout=45)
        require(health().get("status") == "ok", "current server unavailable")
        unit("is-active", SYNC)

    def pause_sync(self):
        unit("stop", SYNC)

    def prepare(self, dest):
        if (DATA / "cache.db").exists():
            kiosk("PYTHONPATH=" + str(dest), "/usr/bin/python3", "-B", "-m",
                  "bluebird_kiosk.services.upgrade_cache", timeout=360)

    def resume_sync(self):
        unit("start", SYNC)

    def restart(self):
        unit("restart", ADMIN, SYNC)
        if self.managed:
            unit("restart", "bluebird-heartbeat.service")

    def healthy(self, slot):
        good = 0
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            time.sleep(1)
            try:
                data = health()
                if data.get("status") != "ok" or (slot != "baseline" and data.get("runtime") != slot):
                    good = 0
                    continue
                subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", SYNC],
                               check=True, timeout=3)
                if self.managed:
                    unit("is-active", "bluebird-heartbeat.service")
                pair = tuple(subprocess.check_output(
                    ["/usr/bin/systemctl", "show", "-p", "MainPID", "--value", name],
                    text=True, timeout=3).strip() for name in (ADMIN, SYNC))
                if "0" in pair or "" in pair:
                    good = 0
                    continue
                if good and last != pair:
                    good = 0
                last = pair
                good += 1
                if good >= 3:
                    return time.monotonic() < deadline
            except (OSError, subprocess.SubprocessError, ValueError, http.client.HTTPException):
                good = 0
        return False


def main():
    os.umask(0o022)
    try:
        device = Device()
        if visitor.KEY.exists():
            require(not POLICY.exists(), "conflicting policies")
            device.managed = True
            phase = run(ROOT, device, read_policy=lambda: visitor.assigned(device),
                        download=device.download)
        else:
            phase = run(ROOT, device)
        return int(phase in ("retry", "recovery_pending", "rolled_back"))
    except BlockingIOError:
        return 0
    except Exception as exc:
        # Never log policy URL, subprocess arguments, license or response body.
        print("Update stopped:", type(exc).__name__, file=sys.stderr)
        if (ROOT / "transaction.json").exists():
            phase = "recovery_pending"
        else:
            phase = "failed"
        write(ROOT / "status.json", dict(phase=phase, at=int(time.time()),
                                        installed=os.readlink(ROOT / "current")))
        return 1


if __name__ == "__main__":
    sys.exit(main())
