"""USB badge checks use a simulated local scheduler. No real device or school writes."""
import importlib.util
import json
from pathlib import Path
import time

import pytest
from fastapi.testclient import TestClient

from bluebird_kiosk.services import dymo

spec = importlib.util.spec_from_file_location(
    "discover", Path(__file__).resolve().parents[3] / "install" / "dymo_discover.py")
discover = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discover)
URI = "usb://DYMO/LabelWriter%20450%20Turbo?serial=demo"


def test_usb_model():
    q, name, driver = discover.identify(URI)
    assert q.startswith("BB-DYMO-") and driver == "lw450t"
    assert name == "DYMO LabelWriter 450 Turbo"
    assert discover.identify(URI.replace("450", "330"))[2] == "lw330t"
    assert discover.identify(URI.replace("450", "400"))[2] == "lw400t"
    assert not discover.identify(URI.replace("450", "350"))
    assert not discover.identify(URI.replace("usb:", "ipp:"))
    assert not discover.identify(URI + "\n-p other")
    assert not discover.identify(URI.replace("DYMO/", "DYMO.example/"))


def test_disconnected_and_unknown(tmp_path, monkeypatch):
    state = tmp_path / "printers.json"
    monkeypatch.setattr(dymo, "STATE", state)
    assert not dymo.status()["ready"]
    state.write_text(json.dumps({"devices": [], "unsupported": True}))
    assert "unsupported" in dymo.status()["message"]
    with pytest.raises(dymo.PrinterError):
        dymo.configure("other", "30364", True)
    with pytest.raises(dymo.PrinterError):
        dymo.print_one("other", "unknown", [])


def test_pin_and_local_only(monkeypatch, tmp_path):
    from bluebird_kiosk import server
    monkeypatch.setattr(server, "LOCAL_CACHE_DB", str(tmp_path / "cache.db"))
    monkeypatch.setattr(dymo.config, "CONF_PATH", tmp_path / "kiosk.conf")
    app = server.create_app()
    client = TestClient(app)
    body = {"queue": "test", "stock": "30364"}
    assert client.get("/admin/printer").status_code == 401
    for path in ["/admin/printer", "/admin/printer/test"]:
        assert client.post(path, json=body).status_code == 401
    app.state.admin_sessions["demo"] = time.monotonic() + 100
    client.headers["X-Admin-Session"] = "demo"
    assert client.get("/admin/printer").status_code == 200
    calls = []
    monkeypatch.setattr(dymo, "print_one", lambda *args, **kwargs: calls.append(args) or 123)
    assert client.post("/admin/printer/test", json=body).json() == {"job": 123}
    assert len(calls) == 1 and calls[0][2][0] == "TEST  /  NO ACCESS"
    assert not dymo.config.CONF_PATH.exists()
    monkeypatch.setattr(dymo, "connection", lambda q: None)
    assert client.post("/admin/printer", json=body).status_code == 200
    assert dymo.config.read_config()["DYMO_AUTO"] == "0"


def test_scheduler_failure(monkeypatch):
    class FakeCups:
        def printFile(self, queue, path, title, opts):
            assert opts["copies"] == "1" and opts["PageSize"] == "w167h288.1"
            assert Path(path).read_bytes().startswith(b"%PDF")
            return 15

        def getJobAttributes(self, job):
            assert job == 15
            return {"job-state": 8}

    monkeypatch.setattr(dymo, "connection", lambda q: FakeCups())
    monkeypatch.setattr(dymo, "render", lambda *a: dymo.Image.new("L", (100, 100)))
    with pytest.raises(dymo.PrinterError, match="stopped"):
        dymo.test_badge("test", "30364")


def test_file_folder_local_only(monkeypatch):
    with pytest.raises(dymo.PrinterError):
        dymo.configure("queue", "30327", True)
    with pytest.raises(dymo.PrinterError):
        dymo.print_one("queue", "30327", [])
    class Local:
        def printFile(self, queue, path, name, opts):
            assert opts["PageSize"] == "w57h248" and opts["copies"] == "1"
            return 27

        def getJobAttributes(self, job):
            return {"job-state": 9}

    monkeypatch.setattr(dymo, "connection", lambda q: Local())
    monkeypatch.setattr(dymo, "render", lambda *a: dymo.Image.new("L", (228, 992)))
    assert dymo.test_badge("queue", "30327") == 27
