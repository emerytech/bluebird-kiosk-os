import base64
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from bluebird_kiosk import config, server
from bluebird_kiosk.services import pairing


@pytest.fixture
def wizard(tmp_path, monkeypatch):
    for name in ("PIN_HASH_PATH", "CONF_PATH", "CONFIGURED_FLAG", "LICENSE_TOKEN_PATH"):
        monkeypatch.setattr(config, name, tmp_path / name)
    monkeypatch.setattr(server, "LOCAL_CACHE_DB", str(tmp_path / "cache.db"))
    return TestClient(server.create_app(), base_url="http://127.0.0.1:7311",
                      headers={"origin": "http://127.0.0.1:7311"})


def test_wizard(wizard, monkeypatch):
    data = {"code": "ABCD2345", "proof": "P"*43}
    def answer(self, action):
        return data
    monkeypatch.setattr(pairing.Pairing, "request", answer)
    start = wizard.post("/firstboot/pair/start")
    assert start.status_code == 200 and data["proof"] not in start.text
    assert base64.b64decode(start.json()["qr"]).startswith(b"\x89PNG")
    headers = {"x-setup-attempt": start.json()["attempt"]}
    assert wizard.post("/firstboot/pair/confirm", headers=headers).status_code == 409
    assert wizard.post("/firstboot/pair/status").status_code == 410
    data = dict(slug="demo", tenant_name="Lab School")
    assert wizard.post("/firstboot/pair/status", headers=headers).json() == data
    data.update(token="T"*43, device_id="bbk-"+"a"*24, slug="wrong")
    assert wizard.post("/firstboot/pair/confirm", headers=headers).status_code == 409
    assert not config.has_license()
    data["slug"] = "demo"
    result = wizard.post("/firstboot/pair/confirm", headers=headers)
    assert result.status_code == 200 and data["token"] not in result.text
    assert config.read_license_token() == data["token"]
    assert config.LICENSE_TOKEN_PATH.stat().st_mode & 0o777 == 0o600
    assert config.read_config()["DEVICE_ID"] == data["device_id"]
    assert 'data-linked="yes"' in wizard.get("/firstboot").text
    assert wizard.post("/firstboot/finalize", json={"pin":"426875"}).status_code == 200
    assert wizard.post("/firstboot/finalize", json={"pin":"426876"}).status_code == 403
    assert wizard.post("/firstboot/pair/start").status_code == 403


def test_foreign_origin(wizard):
    assert wizard.post("/firstboot/pair/start", headers={"origin":"https://example.invalid"}).status_code == 403


def test_iso_has_no_automatic_target_or_operator_access():
    root = Path(__file__).resolve().parents[3]
    cloud = (root / "iso-builder/autoinstall/user-data").read_text()
    assert "interactive-sections: [network, storage, identity]" in cloud
    for token in ("early-commands:", "wipefs", "password:", "authorized-keys:", "curl ", "|| true", "layout: direct"):
        assert token not in cloud
    assert "allow-pw: false" in cloud and "install-server: false" in cloud
    assert "set timeout=-1" in (root/"iso-builder/grub.cfg").read_text()
    assert "systemctl mask ssh.socket ssh.service" in (root/"install/install.sh").read_text()
