"""Upgrade the old image index before replacing the installed kiosk software."""
import json
import sqlite3
from .sync_client import LOCAL_CACHE_PATH, _build_client


def prepare(client):
    cache = client.cache
    previous = {r["media_id"] for r in cache.list_media_blobs()}
    pending = cache.get_state("legacy_upgrade")
    if pending:
        previous.update(json.loads(pending))
    if not previous:
        return True
    cache.set_state("legacy_upgrade", json.dumps(sorted(previous)))
    if not client.pull_manifest(upgrade=True)["ok"]:
        return False
    # Only warm previously cached IDs. Withdrawals are authoritative even if
    # this update has to be retried. Do not send events or run a sync tick.
    for row in cache.list_rows("lw_media"):
        mid = row["id"]
        if mid not in previous or row.get("published") in (False, 0):
            continue
        if not cache.valid_media_blob(mid) and not client._download_media(
                mid, cache.get_media_blob(mid), upgrade=True):
            return False
    cache.set_state("legacy_upgrade", "")
    return True


def main():
    with sqlite3.connect(f"{LOCAL_CACHE_PATH.as_uri()}?mode=ro", uri=True) as db:
        columns = {r[1] for r in db.execute("PRAGMA table_info(media_blobs)")}
        if not columns:
            return 0
        pending = db.execute("SELECT value FROM sync_state WHERE key='legacy_upgrade' AND value!=''").fetchone()
        if not pending and not db.execute("SELECT 1 FROM media_blobs LIMIT 1").fetchone():
            return 0
        if not pending and "source_version" in columns and not db.execute(
            "SELECT 1 FROM media_blobs WHERE source_version IS NULL LIMIT 1"
        ).fetchone():
            return 0
    client = _build_client()
    return 0 if client and client.backend.startswith("https://") and prepare(client) else 1


if __name__ == "__main__":
    raise SystemExit(main())
