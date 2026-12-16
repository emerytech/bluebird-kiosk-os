"""Disposable legacy-index upgrade and offline signage fixtures only."""
from datetime import datetime
import hashlib
import json
from unittest.mock import MagicMock

import pytest
import requests

from bluebird_kiosk.services import beacon_cache as bc
from bluebird_kiosk.services.renderer import collect_slideshow_media
from bluebird_kiosk.services.upgrade_cache import prepare
from .test_sync_client import FakeResponse, _make_client


@pytest.fixture
def old(tmp_path):
    client = _make_client(tmp_path, MagicMock())
    row = dict(id=1, published=1, tenant_id=4, media_version="one")
    client.cache.apply_rows("lw_media", [row])
    path = client.media_dir / "1.bin"
    path.write_bytes(b"photo")
    with client.cache._connect() as db:
        db.execute("INSERT INTO media_blobs(media_id,file_path,etag,fetched_at) VALUES(1,?,'wrong','t')",
                   (str(path),))
    client.cache.queue_event("synthetic", {}, "t")
    client.session.get.return_value = FakeResponse(json_body=dict(
        ok=True, tenant_id=4, rows={"lw_media": [row]}, snapshot_tables=["lw_media"]))
    return client, path


def test_upgrade_requires_snapshot_and_matching_tenant(old):
    c, path = old
    assert not collect_slideshow_media(c.cache)
    body = c.session.get.return_value.json()
    body["snapshot_tables"] = []
    assert not prepare(c)
    body.update(snapshot_tables=["lw_media"], tenant_id=8)
    assert not prepare(c)
    assert path.exists() and not collect_slideshow_media(c.cache)


def test_upgrade_revalidates_bytes_and_never_sends(old):
    c, path = old
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    c.session.get.side_effect = [c.session.get.return_value, FakeResponse(304, headers={
        "X-Content-SHA256": digest, "X-Media-Variant": "image", "X-Media-Version": "one"})]
    assert prepare(c)
    assert c.session.get.call_args.kwargs["headers"]["If-None-Match"] == '"' + digest + '"'
    assert collect_slideshow_media(c.cache)[0]["version"] == "one"
    assert c.cache.pending_event_count() == 1
    c.session.post.assert_not_called()


def test_upgrade_rejects_bare_304_and_retries(old):
    c, path = old
    c.session.get.side_effect = [c.session.get.return_value, FakeResponse(304), FakeResponse(304)]
    assert not prepare(c)
    assert "If-None-Match" not in c.session.get.call_args.kwargs["headers"]
    assert path.is_file() and not collect_slideshow_media(c.cache)


def test_upgrade_withdrawn(old):
    c, path = old
    c.session.get.return_value.json()["rows"]["lw_media"] = []
    assert prepare(c)
    assert not path.exists() and not collect_slideshow_media(c.cache)
    assert c.session.get.call_count == 1


def test_upgrade_resume_after_replacement(old):
    c, path = old
    manifest = c.session.get.return_value
    manifest.json()["rows"]["lw_media"][0]["media_version"] = "two"
    c.session.get.side_effect = [manifest, FakeResponse(503), manifest,
        FakeResponse(body_bytes=b"new", headers={"X-Content-SHA256": hashlib.sha256(b"new").hexdigest(),
                    "X-Media-Version": "two", "X-Media-Variant": "image"})]
    assert not prepare(c)
    assert not collect_slideshow_media(c.cache)
    assert prepare(c)
    assert path.read_bytes() == b"new"
    assert collect_slideshow_media(c.cache)[0]["version"] == "two"


def test_thumb_only_fallback_prefers_original_when_ready(old):
    c, path = old
    thumb = path.with_name("1.thumb.bin")
    thumb.write_bytes(b"small")
    c.cache.record_media_blob(1, str(thumb), None, "t", variant="thumb")
    assert collect_slideshow_media(c.cache)[0]["preview"]
    c.cache.record_media_blob(1, str(path), None, "t")
    assert not collect_slideshow_media(c.cache)[0]["preview"]


URL = "https://bluebird-alerts.com/lab/beacon/d/display"
DISPLAY = bc.key(URL)


@pytest.fixture
def signage(monkeypatch, tmp_path):
    cfg = dict(DEVICE_ID="synthetic", SCHOOL_SLUG="lab", SIGNAGE_URL=URL,
               DISPLAY_MODE="signage", BLUEBIRD_BACKEND="https://bluebird-alerts.com")
    monkeypatch.setattr(bc.config, "read_config", lambda: cfg)
    schedule = dict(fallback_layout_id=1, rules=[])
    board = dict(layout_id=1, pages=[dict(zones=[dict(zone_key="a", x=0, y=0, w=1, h=1)],
        widgets=[dict(zone_key="a", widget_type="announcement", config=dict(text="Hello")),
                 dict(zone_key="a", widget_type="image", config=dict(url="/other/beacon/media/1/abcdef12")),
                 dict(zone_key="a", widget_type="slideshow", config=dict(urls="https://example.invalid/p")),
                 dict(zone_key="a", widget_type="html", config=dict(text="never"))])])

    def read(url, limit):
        if url == URL:
            return b'var TZ=""; var PUBLIC_KEY="display";'
        if url == URL + "/schedule.json":
            return json.dumps(schedule).encode()
        assert url == "https://bluebird-alerts.com/lab/beacon/api/board?layout_id=1"
        return json.dumps(board).encode()

    monkeypatch.setattr(bc, "read", read)
    cache = bc.BeaconCache(tmp_path / "boards")
    assert cache.probe(DISPLAY) == URL + "?kiosk_cache=1"
    return cache, cfg, board, schedule


def test_cold_start_and_recovery(signage, monkeypatch):
    c, cfg, board, schedule = signage
    cold = bc.BeaconCache(c.directory)
    snap = cold.snapshot(DISPLAY, "")
    assert "Hello" in str(snap) and "never" not in str(snap) and not snap["assets"]
    with monkeypatch.context() as m:
        m.setattr(bc, "read", MagicMock(side_effect=requests.ConnectionError))
        cold.tick()
        assert cold.snapshot(DISPLAY, snap["version"]) == {"unchanged": True}
    board["pages"][0]["widgets"][0]["config"]["text"] = "Changed"
    cold.tick()
    assert "Changed" in str(cold.snapshot(DISPLAY, snap["version"]))
    board["pages"].clear()
    cold.tick()
    assert not cold.snapshot(DISPLAY, "") and not list(c.directory.iterdir())


@pytest.mark.parametrize("field", ["SCHOOL_SLUG", "DEVICE_ID", "SIGNAGE_URL", "BLUEBIRD_BACKEND", "DISPLAY_MODE"])
def test_assignment_change_blocks_old_cache(signage, field):
    c, cfg, board, schedule = signage
    cfg[field] = "other"
    assert not c.snapshot(DISPLAY, "")
    c.tick()
    assert not list(c.directory.iterdir())


def test_independent_outputs_exclude_casts(signage, monkeypatch, tmp_path):
    c, cfg, board, schedule = signage
    cfg["DISPLAY_LAYOUT"] = "independent"
    file = tmp_path / "assignments.json"
    monkeypatch.setattr(bc, "OUTPUTS", file)
    file.write_text(json.dumps(dict(outputs={
        "A": dict(mode="signage", url=URL), "B": dict(mode="url", url=URL+"2")})))
    assert list(bc.assignments()) == [DISPLAY]


def test_denied_manifest_purges_snapshot(signage, monkeypatch):
    c, cfg, board, schedule = signage
    monkeypatch.setattr(bc, "read", MagicMock(side_effect=bc.Withdrawn))
    c.tick()
    assert not c.snapshot(DISPLAY, "")


def test_max_age_and_corrupt_cache(signage, monkeypatch):
    c, cfg, board, schedule = signage
    with monkeypatch.context() as m:
        now = bc.time.time()
        m.setattr(bc.time, "time", lambda: now + bc.MAX_AGE + 1)
        assert not c.snapshot(DISPLAY, "")
    next(c.directory.iterdir()).write_bytes(b"partial")
    assert not c.snapshot(DISPLAY, "")


def test_night_rollover_and_schedule(signage):
    c, cfg, board, schedule = signage
    assert bc.window(dict(days_mask=1, start_min=1320, end_min=360), datetime(2026, 12, 14, 2), True)
    schedule["night_mode"] = dict(enabled=True, days_mask=127, start_min=0, end_min=0)
    c.tick()
    assert c.snapshot(DISPLAY, "") == {"night": True}
    schedule.update(night_mode={}, fallback_layout_id=None)
    c.tick()
    assert not c.snapshot(DISPLAY, "")


def test_transient_failure_does_not_publish_partial_json(signage, monkeypatch):
    c, cfg, board, schedule = signage
    before = c.snapshot(DISPLAY, "")
    monkeypatch.setattr(bc.os, "replace", MagicMock(side_effect=OSError))
    board["pages"][0]["widgets"][0]["config"]["text"] = "Changed"
    c.tick()
    assert c.snapshot(DISPLAY, "") == before
    assert not list(c.directory.glob("*.part"))


def test_reachable_shell_alone_is_not_recovery(signage, monkeypatch):
    c, cfg, board, schedule = signage
    original = bc.read

    def partial(url, limit):
        if "/api/board" in url:
            raise requests.ConnectionError()
        return original(url, limit)

    monkeypatch.setattr(bc, "read", partial)
    assert not c.probe(DISPLAY)
    assert "Hello" in str(c.snapshot(DISPLAY, ""))


def test_canonical_public_read_requires_complete_response(monkeypatch):
    session = MagicMock()
    monkeypatch.setattr(bc.requests, "Session", lambda: session)
    get = session.__enter__.return_value.get
    response = get.return_value.__enter__.return_value
    response.status_code = 200
    response.headers = {"Content-Length": "7"}
    response.iter_content.return_value = [b"partial"]
    assert bc.read(URL, 8) == b"partial"
    assert get.call_args.args[0] == "https://bluebirdalerts.com/lab/beacon/d/display"
    assert not get.call_args.kwargs["allow_redirects"]
    response.headers["Content-Length"] = "8"
    with pytest.raises(ValueError):
        bc.read(URL, 8)
    response.status_code = 403
    with pytest.raises(bc.Withdrawn):
        bc.read(URL, 8)
