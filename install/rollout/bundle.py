"""Build the narrow kiosk application bundle from a reviewed Git commit."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

LAUNCHER = "build/live-build/config/includes.chroot/opt/bluebird-kiosk/bin/launch-kiosk-chromium"


def build(repo, ref, output):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args])

    revision = git("rev-parse", "--verify", ref + "^{commit}").decode().strip()
    entries = git("ls-tree", "-r", "--name-only", revision, "--",
                  "apps/bluebird_kiosk", "apps/bluebird_kiosk_cache_ext", LAUNCHER)
    with zipfile.ZipFile(output, "x") as archive:
        for path in entries.decode().splitlines():
            if "/tests/" in path or path.endswith(".toml"):
                continue
            name = "launcher" if path == LAUNCHER else path.removeprefix("apps/")
            archive.writestr(zipfile.ZipInfo(name), git("show", revision + ":" + path))
    return {"revision": revision, "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
            "bytes": output.stat().st_size}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("commit")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(json.dumps(build(Path(__file__).resolve().parents[2], args.commit, args.output)))
