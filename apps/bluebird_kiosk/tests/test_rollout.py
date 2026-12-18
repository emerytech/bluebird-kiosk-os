"""Exercise the real slot controller with synthetic device boundaries."""
import hashlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

REPO = Path(__file__).resolve().parents[3]
TOOLS = REPO / "install/rollout"
sys.path.insert(0, str(TOOLS))
import controller as ctl
import device
from bundle import LAUNCHER

NOW = int(datetime(2026, 12, 16, 7, 30, tzinfo=timezone.utc).timestamp())


def package(extra=None):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name in sorted(ctl.REQUIRED):
            archive.writestr(name, "{}" if name.endswith(".json") else "# candidate")
        if extra:
            archive.writestr(extra, "unexpected")
    return output.getvalue()


class Kiosk:
    def __init__(self, path):
        self.path = path
        (path / "baseline").mkdir()
        ctl.switch(path, "baseline")
        self.calls = []
        self.clock = NOW
        self.quiet = True
        self.match = True
        self.fail = False
        self.p = dict(revision="f" * 40, device_sha256="a" * 64, action="activate",
                      start="23:00", end="02:00", zone="America/Chicago",
                      url="https://lab.invalid/build.zip", expires=NOW + 3600)
        self.approve(package())

    def approve(self, body):
        self.body = body
        self.p.update(sha256=hashlib.sha256(body).hexdigest(), bytes=len(body))

    def run(self):
        return ctl.run(self.path, self, lambda: self.p.copy() if self.p else None,
                       self.download, lambda: self.clock)

    @property
    def active(self):
        return os.readlink(self.path / "current")

    def selected(self, p):
        return self.match

    def download(self, p):
        self.calls.append("download")
        yield self.body

    def safe(self):
        return self.quiet

    def preview(self, dest):
        self.calls.append("preview")
        assert (dest / "launcher").is_file()
        assert self.active == "baseline"

    def pause_sync(self):
        self.calls.append("pause")

    def resume_sync(self):
        self.calls.append("resume")

    def prepare(self, dest):
        self.calls.append("prepare")

    def restart(self):
        self.calls.append("restart:" + self.active)

    def healthy(self, slot):
        return self.active == slot and (slot == "baseline" or not self.fail)


@pytest.fixture
def k(tmp_path):
    return Kiosk(tmp_path)


@pytest.mark.parametrize("reason", ["no_policy", "expired", "other_device"])
def test_no_authorization_no_download(k, reason):
    if reason == "expired":
        k.p["expires"] = k.clock
    if reason == "no_policy":
        k.p = None
    if reason == "other_device":
        k.match = False
    assert k.run() == "held" and not k.calls


@pytest.mark.parametrize(("key", "bad"), [
    ("url", "http://host.invalid/archive.zip"), ("sha256", "X" * 64),
    ("action", "force"), ("start", "24:00"), ("end", "23:00"), ("bytes", 2**31),
])
def test_invalid_approval(k, key, bad):
    k.p[key] = bad
    with pytest.raises(ValueError):
        k.run()
    assert not k.calls


@pytest.mark.parametrize("bad", [b"", b"x", b"excess", b"corruption", b"short"])
def test_failed_download_does_not_install_or_poison_retry(k, bad):
    body = k.body
    k.body = {"excess": body + b"x", "corruption": b"x" * len(body),
              "short": body[:-1]}.get(bad.decode(), bad)
    with pytest.raises(ValueError):
        k.run()
    assert not list(k.path.glob("*.zip")) and not list(k.path.glob("*.part"))
    assert k.active == "baseline"
    k.body = body
    assert k.run() == "installed"


@pytest.mark.parametrize("bad", ["../outside", "/absolute", "bluebird_kiosk/../evil",
                                 "install/install.sh", "bluebird_kiosk/services/sub/f.py"])
def test_unsafe_package_blocked_even_if_pinned(k, bad):
    k.approve(package(bad))
    with pytest.raises(ValueError):
        k.run()
    assert k.calls == ["download"] and k.active == "baseline"


def test_only_verified_selected_slot_activates(k):
    k.p.update(action="stage")
    assert k.run() == "staged" and k.calls == ["download"]
    k.p.update(action="activate")
    k.clock = NOW + 1800  # exact end excluded
    assert k.run() == "deferred"
    k.clock = NOW
    k.quiet = False
    assert k.run() == "deferred" and k.calls == ["download"]
    k.quiet = True
    assert k.run() == k.run() == "installed"
    assert k.active == k.p["sha256"]
    assert k.calls == ["download", "preview", "pause", "prepare", "restart:" + k.active]
    assert (k.path / "baseline").exists()
    status = json.loads((k.path / "status.json").read_text())
    assert status["installed"] == k.active and "url" not in status


def test_cached_bytes_rechecked(k):
    k.p.update(action="stage")
    k.run()
    next(k.path.glob("*.zip")).write_bytes(b"x" * len(k.body))
    k.p.update(action="activate")
    with pytest.raises(ValueError):
        k.run()
    assert k.active == "baseline"
    assert k.run() == "installed"


@pytest.mark.parametrize("reason", ["incident", "revoked", "window", "reassigned"])
def test_last_moment_hold(k, reason):
    def changed(dest):
        if reason == "incident":
            k.quiet = False
        elif reason == "window":
            k.clock += 1800
        elif reason == "reassigned":
            k.match = False
        else:
            k.p = None
    k.prepare = changed
    assert k.run() == "deferred" and k.active == "baseline"
    assert k.calls[-1] == "resume"
    assert not (k.path / "transaction.json").exists()


def test_preflight_failure_keeps_existing_service(k):
    k.prepare = lambda dest: 1 / 0
    assert k.run() == "retry" and k.active == "baseline"
    assert k.calls[-1] == "resume" and not any(x.startswith("restart") for x in k.calls)


def test_startup_failure_restores_then_quarantines(k):
    k.fail = True
    assert k.run() == "rolled_back"
    assert k.active == "baseline" and k.calls[-1] == "restart:baseline"
    assert k.run() == "quarantined"


def test_interrupted_transaction_defers_recovery_on_incident(k):
    restart = k.restart
    k.restart = lambda: sys.exit(2)
    with pytest.raises(SystemExit):
        k.run()
    k.restart = restart
    k.quiet = False
    assert k.run() == "recovery_pending" and k.active == k.p["sha256"]
    k.quiet = True
    assert k.run() == "rolled_back" and k.active == "baseline"


def test_crash_before_switch_resumes_original_sync(k):
    k.prepare = lambda dest: sys.exit(2)
    with pytest.raises(SystemExit):
        k.run()
    assert k.run() == "retry" and k.active == "baseline" and k.calls[-1] == "resume"


def test_two_triggers_are_serialized(k):
    with (k.path / "lock").open("a") as lock:
        ctl.fcntl.flock(lock, ctl.fcntl.LOCK_EX)
        with pytest.raises(BlockingIOError):
            k.run()
    assert not k.calls


def test_quiet_requires_fresh_clear_from_authorized_host(monkeypatch):
    check = runpy.run_path(str(TOOLS / "rollout-check.py"))["quiet"]
    monkeypatch.setitem(check.__globals__, "asleep", lambda: True)
    cfg = dict(BLUEBIRD_BACKEND="https://bluebirdalerts.com", DISPLAY_MODE="signage")
    config = SimpleNamespace(read_config=lambda: cfg, read_license_token=lambda: "synthetic")
    answer = dict(active=False, is_active=False, server_ts=datetime.now(timezone.utc).isoformat())
    import requests
    def get(session, url, **kwargs):
        assert kwargs["allow_redirects"] is False and not session.trust_env
        return SimpleNamespace(status_code=200, json=lambda: answer)
    monkeypatch.setattr(requests.Session, "get", get)
    assert check(config)
    for key in ("active", "is_active", "degraded"):
        answer[key] = True
        assert not check(config)
        answer[key] = False
    answer["server_ts"] = "2000-01-01T00:00:00+00:00"
    assert not check(config)
    cfg["BLUEBIRD_BACKEND"] = "https://lab.invalid"
    assert not check(config)


def test_service_and_button_never_invoke_full_installer_or_browser():
    for path in ("bridge.sh", "run-slot"):
        subprocess.run(["bash", "-n", TOOLS / path], check=True)
    wrapper = (REPO / LAUNCHER).with_name("bluebird-update")
    subprocess.run(["sh", "-n", wrapper], check=True)
    assert "install-kiosk" not in wrapper.read_text()
    assert "bluebird-kiosk.service" not in (TOOLS / "device.py").read_text()
    js = (REPO / "apps/bluebird_kiosk/web/static/admin.js").read_text()
    assert "Reboot now to apply" not in js
    assert "recovery_pending" in js


def test_app_status_is_short_and_distinct_from_installed_os(monkeypatch):
    from bluebird_kiosk.services import heartbeat, system
    status = dict(phase="deferred", installed="b" * 64, target="a" * 64)
    monkeypatch.setattr(system, "rollout_status", lambda: status)
    assert heartbeat._app_version() == "bbbbbbbbbb (deferred aaaaaaaaaa)"
    status["phase"] = "unknown"
    assert heartbeat._app_version() == heartbeat.__version__


def test_status_is_admin_only(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from bluebird_kiosk import server
    monkeypatch.setattr(server, "LOCAL_CACHE_DB", str(tmp_path / "kiosk.db"))
    app = server.create_app()
    client = TestClient(app)
    path = "/admin/system/update-status"
    assert client.get(path).status_code == 401
    assert client.post("/admin/system/check-updates").status_code == 401
    monkeypatch.setattr(server.system, "update_status", lambda lines: {"state": "inactive"})
    monkeypatch.setattr(server.system, "rollout_status", lambda: {"phase": "staged"})
    app.state.admin_sessions["synthetic"] = time.monotonic() + 15
    result = client.get(path, headers={"X-Admin-Session": "synthetic"})
    assert result.json()["rollout"]["phase"] == "staged"
    assert result.headers["cache-control"] == "no-store"


def test_insufficient_disk_before_network(monkeypatch, k):
    monkeypatch.setattr(ctl.shutil, "disk_usage", lambda path: SimpleNamespace(free=1024))
    with pytest.raises(ValueError):
        k.run()
    assert not k.calls


def test_adapter_does_not_restart_chromium_or_the_session(monkeypatch):
    actions = []
    monkeypatch.setattr(device, "unit", lambda *args: actions.append(args))
    device.Device().restart()
    assert actions == [("restart", "bluebird-admin.service", "bluebird-kiosk-sync.service")]


@pytest.mark.parametrize(("outputs", "ok"), [
    ([], False), ([{}], False), ([{"dpms": False}, {"power": False}], True),
    ([{"power": False}, {"power": True}], False),
    ([{"power": False, "dpms": True}], False), ([{"power": 0}], False),
])
def test_all_outputs_must_confirm_sleep(outputs, ok):
    check = runpy.run_path(str(TOOLS / "rollout-check.py"))
    assert check["all_asleep"](outputs) is ok


def test_recovery_observes_original_window_even_if_policy_removed(k):
    restart = k.restart
    k.restart = lambda: sys.exit(2)
    with pytest.raises(SystemExit):
        k.run()
    k.restart = restart
    k.clock = NOW + 3600
    k.p = None
    assert k.run() == "recovery_pending"
    k.clock = NOW + 86400
    assert k.run() == "rolled_back"


def test_legacy_bootstrap_refuses_configured_devices_before_side_effects():
    installer = (REPO / "install/install.sh").read_text()
    gate = installer.index("! -e /etc/bluebird/configured")
    assert gate < installer.index("apt-get update") < installer.index("systemctl restart")
    bridge = (TOOLS / "bridge.sh").read_text()
    assert "systemctl restart" not in bridge
    assert "systemctl reboot" not in bridge


@pytest.mark.parametrize("when", ["before", "after_cache"])
def test_switch_needs_rollback_time(k, when):
    # The clock still reads inside the window, but there is no recovery margin.
    if when == "before":
        k.clock += 1799
    else:
        k.prepare = lambda dest: setattr(k, "clock", NOW + 1799)
    assert k.run() == "deferred"
    assert k.active == "baseline"
    assert k.calls[-1] == ("download" if when == "before" else "resume")
    assert not (k.path / "transaction.json").exists()


def test_short_expiry_never_starts_switch(k):
    k.p["expires"] = k.clock + 15
    assert k.run() == "deferred"
    assert k.calls == ["download"] and k.active == "baseline"


def test_short_closed_interval_inside_margin(k):
    k.p.update(start="01:32", end="01:31")
    assert k.run() == "deferred" and k.active == "baseline"


def test_health_wait_has_wall_clock_limit(monkeypatch):
    elapsed = [0]
    def stall():
        elapsed[0] += 9
        return {}
    monkeypatch.setattr(device.time, "monotonic", lambda: elapsed[0])
    monkeypatch.setattr(device.time, "sleep", lambda _: None)
    monkeypatch.setattr(device, "health", stall)
    assert not device.Device().healthy("baseline")
    assert elapsed[0] <= 36


def test_signed_visitor_activation_and_downgrade_guard(k):
    import base64
    import visitor
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    release = dict(channel="visitor-v1", revision=k.p["revision"], bytes=len(k.body),
                   sha256=k.p["sha256"], sequence=3)
    signature = private.sign(json.dumps(release, sort_keys=True, separators=(",", ":")).encode())
    record = dict(release=release, signature=base64.b64encode(signature).decode(),
                  device_sha256=k.p["device_sha256"], expires=NOW + 1800, action="activate")
    k.p = visitor.verify(record, public, {"sequence": 0}, NOW)
    k.quiet = False
    assert k.run() == "deferred"
    k.quiet = True
    assert k.run() == "installed"
    floor = json.loads((k.path / "visitor-sequence.json").read_text())
    assert floor == {"sequence": 3, "sha256": k.active}
    with pytest.raises(ValueError, match="rollback"):
        visitor.verify(record, public, {"sequence": 4}, NOW)
    release["sequence"] += 1
    with pytest.raises(InvalidSignature):
        visitor.verify(record, public, floor, NOW)


def test_visitor_jobs_exclude_activation(tmp_path, monkeypatch):
    from bluebird_kiosk.services import dymo
    import fcntl
    lock = tmp_path / "visitor.lock"
    lock.touch()
    monkeypatch.setattr(dymo, "UPDATE_KEY", lock)
    monkeypatch.setattr(dymo, "UPDATE_LOCK", lock)
    with lock.open("rb") as updater:
        with dymo.visitor_activity() as allowed:
            assert allowed
            with pytest.raises(BlockingIOError):
                fcntl.flock(updater, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(updater, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with dymo.visitor_activity() as allowed:
            assert not allowed


def test_visitor_requires_fresh_clear_without_sleep(monkeypatch):
    import requests
    check = runpy.run_path(str(TOOLS / "rollout-check.py"))["quiet"]
    cfg = dict(BLUEBIRD_BACKEND="https://bluebirdalerts.com", DISPLAY_MODE="visitor")
    config = SimpleNamespace(read_config=lambda: cfg, read_license_token=lambda: "synthetic")
    answer = dict(active=False, is_active=False, server_ts=datetime.now(timezone.utc).isoformat())

    def get(session, url, **kwargs):
        assert url.endswith("/visitor-update/clear") and not kwargs["allow_redirects"]
        return SimpleNamespace(status_code=200, json=lambda: answer)
    monkeypatch.setattr(requests.Session, "get", get)
    assert not check(config)
    assert check(config, visitor=True)
    answer["active"] = True
    assert not check(config, visitor=True)
