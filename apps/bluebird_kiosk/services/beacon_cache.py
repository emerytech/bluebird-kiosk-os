"""Bounded, assignment-specific offline Beacon snapshots. No cloud HTML is replayed."""
import base64
from datetime import datetime
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
from zoneinfo import ZoneInfo

import requests

from .. import config

OUTPUTS = Path("/var/lib/bluebird-kiosk/display-content.json")
MAX_AGE = 86400
MIB = 1024 ** 2
MAX_BOARD = 16 * MIB
MAX_OUTPUTS = 4
LOG = logging.getLogger(__name__)


def key(url):
    return hashlib.sha256(url.encode()).hexdigest()


def assignments():
    cfg = config.read_config()
    origin = cfg.get("BLUEBIRD_BACKEND", "").rstrip("/")
    slug = cfg.get("SCHOOL_SLUG", "")
    if not (re.fullmatch(r"https://(?:www\.)?bluebird-?alerts\.com", origin)
            and re.fullmatch(r"[\w-]+", slug, re.ASCII) and cfg.get("DEVICE_ID")):
        return {}
    urls = []
    if cfg.get("DISPLAY_LAYOUT") == "independent":
        try:
            outputs = json.loads(OUTPUTS.read_text())["outputs"]
            urls = [o["url"] for o in outputs.values() if o.get("mode") == "signage"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {}
    elif cfg.get("DISPLAY_MODE") == "signage":
        urls = [cfg.get("SIGNAGE_URL", "")]
    prefix = origin + "/" + slug + "/beacon/d/"
    return {key(url): (url, key(cfg["DEVICE_ID"] + "\0" + url))
            for url in urls[:MAX_OUTPUTS] if isinstance(url, str) and url.startswith(prefix)
            and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", url[len(prefix):])}


class Withdrawn(Exception):
    """An authoritative denial is never an offline cache hit."""


def read(url, limit, *, check_only=False):
    # Anonymous public reads only. Do not forward a license, netrc or cookies.
    # The shipped dashed hostname redirects to this canonical origin.
    # Never follow a redirect to a user-controlled host, port or path.
    url = re.sub(r"^https://(?:www\.)?bluebird-?alerts\.com/", "https://bluebirdalerts.com/", url)
    headers = {"Accept-Encoding": "identity", "Cache-Control": "no-cache",
               "User-Agent": "Mozilla/5.0 BlueBirdKiosk"}
    if check_only:
        # The display endpoint is GET-only. Check the publication gate with
        # one byte, closing the stream immediately if a proxy ignores Range.
        headers["Range"] = "bytes=0-0"
    with requests.Session() as session:
        session.trust_env = False
        with session.get(url, stream=True, timeout=(3, 5), allow_redirects=False,
                         headers=headers) as r:
            if r.status_code in (401, 403, 404, 410):
                raise Withdrawn
            if check_only:
                mime = r.headers.get("Content-Type", "").split(";")[0].lower()
                if r.status_code not in (200, 206) or not mime.startswith("image/"):
                    raise ValueError("image authorization unavailable")
                return
            if r.status_code != 200 or r.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("not a complete response")
            size = r.headers.get("Content-Length")
            if size and int(size) > limit:
                raise ValueError("too large")
            buf = bytearray()
            for chunk in r.iter_content(65536):
                buf.extend(chunk)
                if len(buf) > limit:
                    raise ValueError("too large")
            if not buf or (size and len(buf) != int(size)):
                raise ValueError("incomplete")
            return bytes(buf)


def window(rule, now, night=False):
    start, end = rule["start_min"], rule["end_min"]
    minute = now.hour * 60 + now.minute
    day = (now.weekday() + 1) % 7
    if start == end:
        inside = night
    elif start < end:
        inside = start <= minute < end
    else:
        inside = minute >= start or minute < end
    if night and start >= end and minute < end:
        day = (day - 1) % 7
    return inside and (rule["days_mask"] >> day) & 1


def desired(schedule, timezone):
    now = datetime.now(ZoneInfo(timezone) if timezone else None)
    night = schedule.get("night_mode") or {}
    if night.get("enabled") and window(night, now, True):
        return "night"
    fallback = schedule["fallback_layout_id"]
    for rule in schedule.get("profile_rules", []):
        if window(rule, now):
            return rule["layout_id"] if rule.get("content_kind") == "beacon" else fallback
    for rule in schedule["rules"]:
        if window(rule, now):
            return rule["layout_id"]
    return fallback


def project(board, prefix, previous=None):
    """Only immutable public school media and inert text. No live feeds or embeds."""
    assets = {}
    attempted = set()
    unverified = False
    remaining = 10 * MIB
    slug_path = "/" + prefix.split("/", 3)[3]

    def image(path):
        nonlocal remaining, unverified
        if not path or not isinstance(path, str):
            return None
        if re.match(r"^https://(?:www\.)?bluebird-?alerts\.com/", path):
            path = "/" + path.split("/", 3)[3]
        if not re.fullmatch(re.escape(slug_path) + r"/media/[0-9]+/[0-9a-fA-F]{8,128}", path):
            return None
        token = key(path)
        if token not in assets:
            if len(attempted) >= 24 or token in attempted or remaining <= 0:
                return None
            attempted.add(token)
            url = prefix + path[len(slug_path):]
            cached = (previous or {}).get(token)
            try:
                if cached:
                    # A publication can still reference a removed library item.
                    read(url, 1, check_only=True)
                else:
                    data = read(url, min(remaining, 5 * MIB))
            except Withdrawn:
                return None
            except (ValueError, requests.RequestException):
                if not cached:
                    return None
                # A transient fault can use the old offline grace period only.
                unverified = True
            if cached:
                remaining -= len(cached.partition(",")[2]) * 3 // 4
                if remaining < 0:
                    return None
                assets[token] = cached
                return token
            remaining -= len(data)
            if data.startswith(b"\x89PNG\r\n\x1a\n") and data.endswith(b"IEND\xaeB\x60\x82"):
                mime = "png"
            elif data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
                mime = "jpeg"
            elif (data[:4] == b"RIFF" and data[8:12] == b"WEBP"
                  and int.from_bytes(data[4:8], "little") + 8 == len(data)):
                mime = "webp"
            else:
                return None
            assets[token] = "data:image/" + mime + ";base64," + base64.b64encode(data).decode()
        return token

    pages = []
    for page in board["pages"][:32]:
        bg = page.get("background") or board.get("background") or {}
        background = image(bg.get("image"))
        zones = {z["zone_key"]: z for z in page["zones"]}
        items = []
        for widget in page["widgets"][:64]:
            z = zones.get(widget.get("zone_key"))
            if not z:
                continue
            kind = widget["widget_type"]
            cfg = widget.get("config") or {}
            item = {"kind": kind, "rect": [max(0, min(float(z[v]), 1)) for v in "xywh"],
                    "z": int(z.get("z_index") or 0)}
            if kind == "announcement":
                item.update(title=str(cfg.get("title") or "")[:512], text=str(cfg.get("text") or "")[:8192])
            elif kind in ("image", "slideshow"):
                paths = [cfg.get("url")] if kind == "image" else str(cfg.get("urls") or "").splitlines()
                keys = [k for path in paths[:24] if path and (k := image(path.strip()))]
                if not keys:
                    continue
                item.update(images=keys, seconds=max(3, int(cfg.get("interval_seconds") or 8)))
            elif kind != "clock":
                continue
            items.append(item)
        if items or background:
            color = bg.get("color") or ""
            pages.append({"items": items, "background": background,
                          "color": color if re.fullmatch(r"#[0-9a-fA-F]{6}", color) else "#091932",
                          "seconds": max(3, min(3600, int(page.get("duration_seconds") or 15)))})
    return {"pages": pages, "assets": assets}, unverified


class BeaconCache:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.zones = {}
        self.lock = threading.Lock()

    def load(self, scope):
        path = self.directory / (scope + ".json")
        try:
            if self.directory.is_symlink() or path.is_symlink() or path.stat().st_size > MAX_BOARD:
                return None
            data = json.loads(path.read_bytes())
            if (data["scope"] == scope and 0 <= time.time() - data["saved"] < MAX_AGE
                    and all(k in data for k in ("layout", "pages", "assets", "version", "timezone", "schedule"))):
                return data
        except (OSError, ValueError, TypeError, KeyError):
            pass
        return None

    def snapshot(self, display, known):
        target = assignments().get(display)
        if not target:
            return {}
        data = self.load(target[1])
        if not data:
            return {}
        try:
            layout = desired(data["schedule"], data["timezone"])
        except (AttributeError, ValueError, KeyError, TypeError):
            return {}
        if layout == "night":
            return {"night": True}
        if data["layout"] != layout:
            return {}
        if not data["pages"]:
            return {}
        if known == data["version"]:
            return {"unchanged": True}
        return {k: data[k] for k in ("pages", "assets", "version", "timezone")}

    def save(self, path, data):
        payload = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        if len(payload) > MAX_BOARD or shutil.disk_usage(self.directory).free < 1024*MIB + len(payload):
            raise ValueError("cache capacity")
        with tempfile.NamedTemporaryFile(dir=self.directory, prefix="snapshot-", suffix=".part", delete=False) as f:
            try:
                f.write(payload)
                f.flush()
                os.fsync(f.fileno())
                os.replace(f.name, path)
            finally:
                Path(f.name).unlink(missing_ok=True)

    def refresh(self, display, probe=False):
        target = assignments().get(display)
        if not target:
            return None
        url, scope = target
        path = self.directory / (scope + ".json")
        prefix = url.rsplit("/d/", 1)[0]
        ready = None
        confirmed = False
        try:
            if probe:
                # Only the boot page may probe HTML (GET records display presence).
                # Extract the validated timezone, never serve downloaded code locally.
                shell = read(url, MIB)
                tz = re.search(rb'var TZ="([A-Za-z0-9_+/.-]*)";', shell)
                if not tz or b'var PUBLIC_KEY="' + url.rsplit("/", 1)[1].encode() + b'";' not in shell:
                    return None
                self.zones[scope] = tz[1].decode()
                ready = url + "?kiosk_cache=1"
            old = self.load(scope)
            zone = self.zones.get(scope, old["timezone"] if old else None)
            if zone is None:
                return None
            schedule = json.loads(read(url + "/schedule.json", 128 * 1024))
            layout = desired(schedule, zone)
            if layout == "night":
                confirmed = True
                if not old or old["layout"] != layout or old["schedule"] != schedule:
                    path.unlink(missing_ok=True)
                    self.save(path, dict(scope=scope, layout=layout, schedule=schedule, timezone=zone,
                                         saved=time.time(), pages=[], assets={}, version="night"))
                return ready
            if type(layout) is not int or layout <= 0 or (old and old["layout"] != layout):
                path.unlink(missing_ok=True)
            if type(layout) is not int or layout <= 0:
                return ready
            board = json.loads(read(prefix + "/api/board?layout_id=" + str(layout), MIB))
            if board["layout_id"] != layout or not isinstance(board["pages"], list):
                raise ValueError("layout mismatch")
            # Do not leave a healthy offline board for an HTML shell whose
            # content API is still down. Local save errors, however, should
            # never prevent a verified online board from loading.
            confirmed = True
            if not board["pages"]:
                path.unlink(missing_ok=True)
                return ready
            previous = old if old and old["layout"] == layout else {}
            data, unverified = project(board, prefix, previous.get("assets"))
            if not data["pages"]:
                path.unlink(missing_ok=True)
                return ready
            data.update(scope=scope, layout=layout, schedule=schedule, timezone=zone)
            saved = previous["saved"] if unverified else time.time()
            data.update(version=key(json.dumps(data, sort_keys=True)), saved=saved)
            if assignments().get(display) == target:
                if (previous.get("version") != data["version"] or
                        saved - previous["saved"] >= 3600):
                    try:
                        self.save(path, data)
                    except (OSError, ValueError):
                        if previous.get("assets", {}).keys() - data["assets"].keys():
                            # A full disk must not keep a withdrawn image eligible.
                            path.unlink(missing_ok=True)
                        raise
                return ready
        except Withdrawn:
            path.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, requests.RequestException):
            LOG.debug("Beacon snapshot unavailable")
            return ready if confirmed else None
        return None

    def probe(self, display):
        if not self.lock.acquire(blocking=False):
            return None
        try:
            if self.directory.is_symlink():
                return None
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            return self.refresh(display, probe=True)
        finally:
            self.lock.release()

    def tick(self):
        with self.lock:
            if self.directory.is_symlink():
                return
            current = assignments()
            scopes = {pair[1] for pair in current.values()}
            for path in self.directory.glob("*"):
                if (re.fullmatch(r"[0-9a-f]{64}\.json", path.name)
                        and (path.stem not in scopes or not self.load(path.stem))):
                    path.unlink(missing_ok=True)
                elif path.match("snapshot-*.part"):
                    path.unlink(missing_ok=True)
            self.zones = {k: v for k, v in self.zones.items() if k in scopes}
            for display in current:
                self.refresh(display)

    def run(self):
        while True:
            try:
                self.tick()
            except Exception:
                LOG.warning("Beacon cache refresh unavailable")
            time.sleep(60)
