"""QR setup. The polling credential never enters the browser or QR."""
import base64
import io
import re
import secrets
import threading
import time

import requests
from fastapi import HTTPException

from .. import config

ORIGIN = "https://bluebirdalerts.com"


class Pairing:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.proof = None
        self.campus = None
        self.deadline = 0
        self.attempt = None

    def request(self, action):
        host = config.read_config()["BLUEBIRD_BACKEND"].rstrip("/")
        if host not in (ORIGIN, "https://bluebird-alerts.com"):
            raise HTTPException(409, "Use manual enrollment on this server.")
        headers = {"Authorization": "Bearer " + self.proof} if self.proof else {}
        try:
            resp = requests.post(ORIGIN + "/api/public/kiosk/pair/" + action,
                                 headers=headers, timeout=12, allow_redirects=False)
            if resp.status_code == 410:
                self.reset()
                raise HTTPException(410, "Code expired. Request a new code.")
            if resp.status_code not in (200, 202):
                raise HTTPException(502, "Pairing unavailable. Check the license or enter it manually.")
            data = resp.json()
            if not isinstance(data, dict):
                raise ValueError
            return data
        except (requests.RequestException, ValueError):
            raise HTTPException(502, "Check your network connection and retry.")

    def handle(self, action, attempt):
        with self.lock:
            if config.is_configured() or config.has_license():
                raise HTTPException(409, "Already linked.")
            if action == "start":
                import qrcode
                self.reset()
                data = self.request(action)
                code = data.get("code")
                if (not re.fullmatch("[A-Z2-9]{8}", str(code or ""))
                        or not re.fullmatch("[A-Za-z0-9_-]{43}", str(data.get("proof", "")))):
                    raise HTTPException(502, "Invalid response.")
                buf = io.BytesIO()
                qrcode.make(ORIGIN + "/activate#" + code).save(buf, format="PNG")
                self.proof = data["proof"]
                self.attempt = secrets.token_hex(12)
                self.deadline = time.monotonic() + 600
                return dict(code=code, attempt=self.attempt, qr=base64.b64encode(buf.getvalue()).decode())
            if not self.proof or self.attempt != attempt or time.monotonic() >= self.deadline:
                raise HTTPException(410, "Request a new code.")
            if action not in ("status", "confirm") or (action == "confirm" and not self.campus):
                raise HTTPException(409, "Wait for approval before confirming.")
            data = self.request(action)
            if data.get("state") == "waiting":
                return {"state": "waiting"}
            slug = data.get("slug")
            name = data.get("tenant_name")
            if (not isinstance(slug, str) or not re.fullmatch("[a-z0-9-]{1,64}", slug)
                    or not isinstance(name, str) or not name.isprintable() or not name):
                raise HTTPException(502, "Invalid school details.")
            if action == "status":
                self.campus = (slug, name)
            else:
                if (self.campus != (slug, name)
                        or not re.fullmatch("bbk-[a-f0-9]{24}", data.get("device_id", ""))
                        or not re.fullmatch("[a-zA-Z0-9_-]{43}", data.get("token", ""))):
                    raise HTTPException(409, "School details changed. Stop and verify with IT.")
                config.write_config({"SCHOOL_SLUG": slug, "DEVICE_ID": data["device_id"],
                                     "BLUEBIRD_BACKEND": ORIGIN,
                                     "LEGACY_WALL_URL": config.derive_legacy_wall_url(ORIGIN, slug)})
                config.write_license_token(data["token"])
                self.reset()
            return {"slug": slug, "tenant_name": name}
