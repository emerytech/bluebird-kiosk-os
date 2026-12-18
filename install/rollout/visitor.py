"""Opt-in Visitor channel. Verify a signed release independently of the dashboard."""
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from controller import ROOT, require, validate, write

KEY = Path("/etc/bluebird-visitor.pub")
BASE = "https://bluebirdalerts.com/api/public/kiosk/visitor-update/"


def verify(record, key, floor, now):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    from cryptography.hazmat.primitives.serialization import load_pem_public_key

    public = load_pem_public_key(key)
    require(isinstance(public, Ed25519PublicKey), "release key")
    release = record["release"]
    public.verify(base64.b64decode(record["signature"], validate=True),
                  json.dumps(release, sort_keys=True, separators=(",", ":")).encode())
    sequence = release["sequence"]
    digest = release["sha256"]
    require(release["channel"] == "visitor-v1" and type(sequence) is int and sequence > 0, "channel")
    require(sequence > floor["sequence"] or
            (sequence == floor["sequence"] and digest == floor["sha256"]), "rollback")
    expiry = record["expires"]
    require(type(expiry) is int and expiry <= now + 1860, "expiry")
    def clock(ts):
        return datetime.fromtimestamp(ts, timezone.utc).strftime("%H:%M")
    policy = dict(action=record["action"], sha256=digest, bytes=release["bytes"],
                  revision=release["revision"], device_sha256=record["device_sha256"],
                  url=BASE + digest + ".zip", zone="UTC", start=clock(expiry - 1800),
                  end=clock(expiry), expires=expiry, sequence=sequence)
    validate(policy)
    return policy


def assigned(device):
    record = json.loads(device.request("assignment"))
    if not record:
        return None
    path = ROOT / "visitor-sequence.json"
    floor = json.loads(path.read_text()) if path.exists() else {"sequence": 0}
    return verify(record, KEY.read_bytes(), floor, time.time())


def remember(root, policy):
    if "sequence" in policy:
        write(root / "visitor-sequence.json",
              dict(sequence=policy["sequence"], sha256=policy["sha256"]))
