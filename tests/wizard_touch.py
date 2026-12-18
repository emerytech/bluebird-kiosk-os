"""Run with Python Playwright and Chrome. Only static files and fake responses."""
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

WEB = Path(__file__).resolve().parents[1] / "apps/bluebird_kiosk/web"


def fake(route):
    url = urlparse(route.request.url)
    assert url.netloc == "setup.invalid"
    if url.path == "/":
        return route.fulfill(content_type="text/html", path=WEB / "templates/firstboot.html")
    if url.path.startswith("/static/"):
        return route.fulfill(path=WEB / "static" / Path(url.path).name)
    if url.path == "/firstboot/wifi/scan":
        return route.fulfill(json={"networks": [
            {"ssid": "Lab", "security": "WPA2", "signal": 88, "in_use": False}
        ], "status": {}})
    if url.path == "/firstboot/license/redeem":
        return route.fulfill(json={"slug": "lab", "tenant_name": "Lab"})
    return route.fulfill(status=404, json={"detail": "Pairing disabled"})


def exercise(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, has_touch=True)
    page.set_default_timeout(3500)
    page.route("**/*", fake)
    page.goto("https://setup.invalid")
    page.tap("#btn-start")
    page.tap(".wifi-row button")
    page.wait_for_selector(".osk-open")
    page.tap("#btn-wifi-cancel")
    page.tap("#btn-network-continue")
    page.tap("#manual")
    page.wait_for_selector(".osk-open")
    page.locator("#license-input").fill("BB-2345-6789-ABCD")
    button = page.locator("#btn-license")
    box = button.bounding_box()
    assert box["y"] + box["height"] <= page.locator(".osk-open").bounding_box()["y"]
    button.tap()
    page.wait_for_selector('[data-step="3"].active')
    assert not page.locator(".osk-open").count()
    page.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        chrome = playwright.chromium.launch(channel="chrome", args=["--disable-background-networking"])
        for size in ((1280, 720), (1366, 768), (1920, 1080)):
            exercise(chrome, *size)
            print("PASS", size)
        chrome.close()
