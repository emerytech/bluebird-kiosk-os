"""Offline packaging. Only public material goes into the output directory."""
import argparse
import base64
import json
from pathlib import Path
import tempfile

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from bundle import build
from controller import unpack, MAX_BYTES


def publish(repo, revision, sequence, private, output):
    if not isinstance(private, Ed25519PrivateKey) or sequence < 1:
        raise ValueError("expected Ed25519 key and positive release number")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        folder = Path(tmp)
        archive = folder / "release.zip"
        release = build(repo, revision, archive)
        if release["bytes"] > MAX_BYTES:
            raise ValueError("package too large")
        unpack(archive, folder)
        release.update(sequence=sequence, channel="visitor-v1")
        signature = private.sign(json.dumps(release, sort_keys=True, separators=(",", ":")).encode())
        key = private.public_key().public_bytes(serialization.Encoding.PEM,
                                                serialization.PublicFormat.SubjectPublicKeyInfo)
        public = output / "visitor.pub"
        if public.exists() and public.read_bytes() != key:
            raise ValueError("signing key mismatch")
        if not public.exists():
            public.write_bytes(key)
        archive.replace(output / (release["sha256"] + ".zip"))
        metadata = folder / "current.json"
        metadata.write_text(json.dumps(dict(release=release, signature=base64.b64encode(signature).decode())))
        metadata.replace(output / "current.json")
        return release


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("revision")
    parser.add_argument("sequence", type=int)
    parser.add_argument("private_key", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.private_key.resolve().is_relative_to(args.output.resolve()):
        parser.error("keep private key outside release directory")
    key = serialization.load_pem_private_key(args.private_key.read_bytes(), password=None)
    print(json.dumps(publish(Path(__file__).resolve().parents[2], args.revision, args.sequence, key, args.output)))
