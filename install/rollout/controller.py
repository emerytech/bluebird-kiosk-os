"""Root-owned application updater. No installer, package manager or display commands."""
from datetime import datetime
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
import urllib.request
import zipfile
from zoneinfo import ZoneInfo

ROOT = Path("/opt/bluebird-rollout")
POLICY = Path("/etc/bluebird-rollout.json")
MAX_BYTES = 8 * 1024**2
REQUIRED = {"launcher", "bluebird_kiosk/__init__.py", "bluebird_kiosk/server.py",
            "bluebird_kiosk/services/sync_client.py", "bluebird_kiosk/services/upgrade_cache.py",
            "bluebird_kiosk_cache_ext/manifest.json", "bluebird_kiosk_cache_ext/rules.json",
            "bluebird_kiosk/web/templates/legacy_wall.html",
            "bluebird_kiosk/web/templates/beacon_offline.html"}
ALLOWED = re.compile(r"launcher|bluebird_kiosk/web/static/setup-logo\.png|bluebird_kiosk_cache_ext/(manifest|rules)\.json|"
                     r"bluebird_kiosk/((services/)?\w+\.py|web/(static/[\w.-]+\.(css|js)|templates/\w+\.html))")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def policy():
    try:
        with POLICY.open() as stream:
            info = os.fstat(stream.fileno())
            require(info.st_uid == 0 and stat.S_ISREG(info.st_mode) and not info.st_mode & 0o022,
                    "unsafe policy")
            return json.load(stream)
    except FileNotFoundError:
        return None


def validate(p):
    require(isinstance(p, dict) and p.get("action") in ("stage", "activate"), "action")
    for key, size in (("sha256", 64), ("revision", 40), ("device_sha256", 64)):
        require(re.fullmatch(r"[0-9a-f]{%d}" % size, p[key]), key)
    require(type(p["bytes"]) is int and 0 < p["bytes"] <= MAX_BYTES, "size")
    require(re.fullmatch(r"https://[a-zA-Z0-9.-]+/[a-zA-Z0-9._/-]+\.zip", p["url"]), "url")
    require(type(p["expires"]) is int, "expiry")
    ZoneInfo(p["zone"])
    for key in ("start", "end"):
        require(re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", p[key]), "clock")
    require(p["start"] != p["end"], "empty window")


def in_window(p, now):
    clock = datetime.fromtimestamp(now, ZoneInfo(p["zone"])).strftime("%H:%M")
    start, end = p["start"], p["end"]
    return start <= clock < end if start < end else clock >= start or clock < end


# Reserve time for two service restarts, readiness checks and a new
# incident check. Recovery itself can use the remainder of the window.
RECOVERY_MARGIN = 300


def can_start(p, now):
    if now + RECOVERY_MARGIN >= p["expires"]:
        return False
    # Check each minute boundary, including overnight and DST transitions.
    minute = int(now // 60) * 60
    return all(in_window(p, minute + offset)
               for offset in range(0, RECOVERY_MARGIN + 1, 60))


def flush(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, sort_keys=True) + "\n")
    tmp.chmod(0o644)
    flush(tmp)
    tmp.replace(path)
    flush(path.parent)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(p):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    with opener.open(p["url"], timeout=15) as response:
        require(response.status == 200 and int(response.headers["Content-Length"]) == p["bytes"],
                "response")
        while chunk := response.read(65536):
            yield chunk


def unpack(archive, dest):
    names = set()
    size = 0
    with zipfile.ZipFile(archive) as bundle:
        for item in bundle.infolist():
            name = item.filename
            size += item.file_size
            require(size <= MAX_BYTES and len(names) < 256 and ALLOWED.fullmatch(name)
                    and name not in names and item.compress_type == zipfile.ZIP_STORED
                    and not stat.S_ISLNK(item.external_attr >> 16), "unexpected entry")
            names.add(name)
            target = dest / name
            target.parent.mkdir(parents=True, exist_ok=True)
            data = bundle.read(item)
            if name.endswith(".py"):
                compile(data, name, "exec")
            elif name.endswith(".json"):
                json.loads(data)
            target.write_bytes(data)
            target.chmod(0o755 if name == "launcher" else 0o644)
            flush(target)
    require(REQUIRED <= names, "missing files")
    for folder in sorted((x for x in dest.rglob("*") if x.is_dir()), reverse=True):
        flush(folder)


def stage(root, p, download):
    require(shutil.disk_usage(root).free >= 1024**3 + 2 * MAX_BYTES, "space")
    key = p["sha256"]
    archive = root / (key + ".zip")
    if not archive.exists():
        part = root / "download.part"
        digest = hashlib.sha256()
        try:
            with part.open("wb") as stream:
                for block in download(p):
                    require(stream.tell() + len(block) <= p["bytes"], "oversized")
                    stream.write(block)
                    digest.update(block)
                require(stream.tell() == p["bytes"] and digest.hexdigest() == key, "bad download")
            flush(part)
            part.replace(archive)
            flush(root)
        finally:
            part.unlink(missing_ok=True)
    if archive.stat().st_size != p["bytes"] or hashlib.sha256(archive.read_bytes()).hexdigest() != key:
        archive.unlink()
        raise ValueError("bad cached package")
    return archive


def switch(root, name):
    require(name == "baseline" or re.fullmatch("[0-9a-f]{64}", name), "slot")
    tmp = root / "next"
    tmp.unlink(missing_ok=True)
    tmp.symlink_to(name)
    tmp.replace(root / "current")
    flush(root)


def run(root, system, read_policy=policy, download=fetch, now=time.time):
    with (root / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return transaction(root, system, read_policy, download, now)


def transaction(root, system, read_policy, download, now):
    state = root / "status.json"
    journal = root / "transaction.json"
    active = os.readlink(root / "current")
    target = None
    require(active == "baseline" or re.fullmatch("[0-9a-f]{64}", active), "bad current slot")
    require((root / "current").is_dir(), "missing current slot")

    def status(phase):
        record = dict(phase=phase, installed=active, target=target)
        try:
            last = json.loads(state.read_text())
        except (OSError, ValueError):
            last = {}
        if not isinstance(last, dict) or any(last.get(k) != v for k, v in record.items()):
            write(state, dict(**record, at=int(now())))
        print(phase, flush=True)
        return phase

    def recover():
        nonlocal active, target
        saved = json.loads(journal.read_text())
        target = saved["target"]
        if active == saved["previous"] and saved["step"] == "preparing":
            # No pointer change. A hard stop during cache verification must
            # never leave sync disabled, or force an unnecessary admin restart.
            system.resume_sync()
            journal.unlink()
            flush(root)
            return status("retry")
        if not ((saved.get("visitor") or in_window(saved, now())) and system.safe()
                and (saved.get("visitor") or in_window(saved, now()))):
            return status("recovery_pending")
        saved["step"] = "restoring"
        write(journal, saved)
        switch(root, saved["previous"])
        active = saved["previous"]
        system.restart()
        require(system.healthy(active), "rollback not ready")
        write(root / (target + ".failed"), {"target": target})
        journal.unlink()
        flush(root)
        return status("rolled_back")

    if journal.exists():
        return recover()
    p = read_policy()
    if p is None:
        return status("held")
    validate(p)
    target = p["sha256"]
    if target == active:
        return status("installed")
    if now() >= p["expires"] or not system.selected(p):
        return status("held")
    if (root / (target + ".failed")).exists():
        return status("quarantined")
    if not (root / (target + ".zip")).exists():
        # Never prune a previous release to make room.
        if "sequence" in p:
            # Verified archives can be downloaded again. Keep the active and
            # previous application directories intact for rollback.
            for old in sorted(root.glob("*.zip"), key=lambda f: f.stat().st_mtime)[:-2]:
                if re.fullmatch(r"[0-9a-f]{64}\.zip", old.name):
                    old.unlink()
        else:
            require(len(list(root.glob("*.zip"))) < 12, "review retained packages")
        status("downloading")
    archive = stage(root, p, download)
    if p["action"] != "activate":
        return status("staged")

    def eligible():
        return (can_start(p, now()) and system.selected(p) and system.safe()
                and read_policy() == p and can_start(p, now()))

    if not eligible():
        return status("deferred")
    # Always re-extract verified bytes. Never reuse a partially prepared slot.
    dest = root / target
    if dest.exists():
        # Do not overwrite any old rollback slot. Only remove a matching
        # unactivated candidate whose preparation was interrupted or deferred.
        require(target != active and not dest.is_symlink() and
                (root / (target + ".pending")).exists(), "retained release")
        shutil.rmtree(dest)
    status("checking")
    with tempfile.TemporaryDirectory(dir=root, prefix="prepare-") as tmp:
        candidate = Path(tmp)
        candidate.chmod(0o755)
        unpack(archive, candidate)
        system.preview(candidate)
        write(root / (target + ".pending"), {})
        candidate.rename(dest)
        flush(root)
    if not eligible():
        return status("deferred")
    previous = active
    write(journal, dict(previous=previous, target=target, step="preparing",
                        zone=p["zone"], start=p["start"], end=p["end"], visitor="sequence" in p))
    try:
        system.pause_sync()
        system.prepare(dest)
        if not eligible():
            system.resume_sync()
            journal.unlink()
            flush(root)
            return status("deferred")
        switch(root, target)
        active = target
        system.restart()
        require(system.healthy(target), "candidate not ready")
    except Exception:
        active = os.readlink(root / "current")
        return recover()
    if "sequence" in p:
        from visitor import remember
        remember(root, p)
    (root / (target + ".pending")).unlink(missing_ok=True)
    journal.unlink()
    flush(root)
    return status("installed")
