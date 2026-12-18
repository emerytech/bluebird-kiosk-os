"""Local DYMO output. Only render plain badge text, never send ZPL to a DYMO."""
from __future__ import annotations

from contextlib import contextmanager
import fcntl
import hashlib
import json
import re
import tempfile
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .. import config

STATE = Path("/run/bluebird-dymo/printers.json")
# Exact CUPS PageSize keys from Ubuntu's printer-driver-dymo PPDs (points).
MEDIA = {
    "30364": ("Name badge", "w167h288.1", 167, 288),
    "30857": ("Badge", "w167h288.2", 167, 288),
    "11356": ("Name badge", "w118h252", 118, 252),
    "99014": ("Name badge", "w154h286.1", 154, 286),
    "30256": ("Shipping", "w167h288", 167, 288),
    "30323": ("Shipping", "w154h286", 154, 286),
    "30252": ("Address", "w79h252", 79, 252),
}
TEST_MEDIA = {"30327": ("File folder (test only)", "w57h248", 57, 248)}
DESTINATION = "usb-dymo.invalid"
_LOCK = threading.Lock()


class PrinterError(Exception):
    pass


def devices():
    try:
        if time.time() - STATE.stat().st_mtime > 45:
            raise PrinterError("USB discovery is offline. Check the printer and restart the kiosk.")
        data = json.loads(STATE.read_text())
    except (OSError, ValueError):
        raise PrinterError("Waiting for USB discovery. Refresh in 15 seconds.") from None
    if not data["devices"] and data["unsupported"]:
        raise PrinterError("This DYMO model is unsupported. Check the model number.")
    return data["devices"]


def connection(queue):
    if not any(d["queue"] == queue for d in devices()):
        raise PrinterError("Connect the selected DYMO by USB, power it on and refresh.")
    try:
        import cups
        client = cups.Connection(host="/run/cups/cups.sock")
        uri = client.getPrinters().get(queue, {}).get("device-uri", "")
        if (not uri.lower().startswith("usb://dymo/") or
                "BB-DYMO-" + hashlib.sha256(uri.encode()).hexdigest()[:12] != queue):
            raise PrinterError("Local printer identity changed. Check the USB connection.")
        attrs = client.getPrinterAttributes(queue)
        if not attrs.get("printer-is-accepting-jobs") or attrs.get("printer-state") == 5:
            raise PrinterError("Printer is unavailable or paused. Check power, USB and labels.")
        return client
    except (ImportError, RuntimeError, OSError):
        raise PrinterError("Cannot reach the local print service.") from None


def status():
    cfg = config.read_config()
    result = dict(queue=cfg.get("DYMO_QUEUE", ""), stock=cfg.get("DYMO_STOCK", ""),
                  automatic=cfg.get("DYMO_AUTO") == "1", devices=[], ready=False,
                  media={k: v[0] for k, v in (MEDIA | TEST_MEDIA).items()})
    try:
        result["devices"] = devices()
        if not result["devices"]:
            result["message"] = "No supported USB DYMO detected. Connect power and USB, then refresh."
        elif not result["queue"]:
            result["message"] = "Choose the printer and the number on your label roll."
        else:
            connection(result["queue"])
            result.update(ready=True, message="Connected. Check the label roll before printing.")
    except PrinterError as exc:
        result["message"] = str(exc)
    return result


def configure(queue, stock, automatic):
    if stock in TEST_MEDIA:
        raise PrinterError("This roll is for local test prints only.")
    if not queue and not automatic:
        stock = ""
    else:
        if stock not in MEDIA:
            raise PrinterError("Choose a supported label roll.")
        connection(queue)
    config.write_config({"DYMO_QUEUE": queue, "DYMO_STOCK": stock,
                         "DYMO_AUTO": "1" if automatic else "0"})


def fields(payload):
    # Accept only the six fields of the server's visitor template.
    parts = re.findall(r"\^FD([^\^~\r\n]{0,128})\^FS", str(payload)[:4096])
    if (len(parts) != 6 or parts[0] != "VISITOR" or not parts[1].strip()
            or not parts[2].startswith("Here to see: ") or not parts[3].startswith("Badge ")):
        raise PrinterError("Unsupported badge format.")
    return parts


def render(stock, lines):
    if stock == "30327":
        # The narrow die-cut label occupies only part of the backing paper.
        page = Image.new("L", (992, 228), 255)
        draw = ImageDraw.Draw(page)
        for y, size, text in [(131, 42, "TEST  /  NO ACCESS"), (181, 31, "Sample Visitor   •   BlueBird   •   30327")]:
            font = ImageFont.truetype("DejaVuSans-Bold.ttf", size)
            draw.text((500, y), text, font=font, anchor="mm", fill=0)
        return page.transpose(Image.Transpose.ROTATE_90)
    _, _, width, height = MEDIA[stock]
    # Draw landscape at 4 pixels/pt, inside the PPD's imageable area, then rotate
    # into the driver's portrait feed direction. No dependence on desktop scaling.
    page = Image.new("L", (height * 4, width * 4), 255)
    draw = ImageDraw.Draw(page)
    title, name, host, number, stamp, school = lines
    rows = [(title, 21), (name, 32), (host, 17), (number + "   " + stamp, 15), (school, 15)]
    left, right, top, room = 88, page.width - 32, 32, page.height - 64
    for text, fraction in rows:
        block = room * fraction // 100
        black = text == title and top == 32
        if black:
            draw.rectangle((left, top, right, top + block), fill=0)
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", max(16, int(block * .77)))
        label = text.strip()
        while label and draw.textlength(label, font=font) > right - left - 24:
            if font.size > 27:
                font = font.font_variant(size=font.size - 3)
            else:
                if len(label) <= 1:
                    break
                label = label[:-2].rstrip() + "…"
        draw.text(((left + right) // 2, top + block // 2), label, anchor="mm",
                  fill=255 if black else 0, font=font)
        top += block
    return page.transpose(Image.Transpose.ROTATE_90)


def print_one(queue, stock, lines, *, local_test=False):
    media = MEDIA | TEST_MEDIA if local_test else MEDIA
    if stock not in media:
        raise PrinterError("Choose a label size first.")
    if not _LOCK.acquire(blocking=False):
        raise PrinterError("Printer busy. Wait for the previous badge.")
    try:
        client = connection(queue)
        with tempfile.NamedTemporaryFile(suffix=".pdf") as doc:
            render(stock, lines).save(doc, "PDF", resolution=288)
            doc.flush()
            job = client.printFile(queue, doc.name, "BlueBird badge",
                                   {"PageSize": media[stock][1], "copies": "1",
                                    "job-sheets": "none,none", "print-scaling": "none"})
        deadline = time.monotonic() + 25
        while time.monotonic() < deadline:
            state = client.getJobAttributes(job)["job-state"]
            if state == 9:
                return job
            if state in (7, 8):
                raise PrinterError("Print canceled or stopped. Check the printer and labels.")
            time.sleep(.5)
        client.cancelJob(job)
        raise PrinterError("Print timed out. Check for a badge before retrying.")
    except PrinterError:
        raise
    except Exception:
        raise PrinterError("Print status unknown. Check the printer before retrying.") from None
    finally:
        _LOCK.release()


UPDATE_KEY = Path("/etc/bluebird-visitor.pub")
UPDATE_LOCK = Path("/opt/bluebird-rollout/visitor.lock")


@contextmanager
def visitor_activity():
    """Keep the updater out of a visitor request or claim-to-ack print cycle."""
    if not UPDATE_KEY.exists():
        yield True
        return
    try:
        stream = UPDATE_LOCK.open("rb")
    except OSError:
        yield False
        return
    with stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def test_badge(queue, stock):
    with visitor_activity() as ready:
        if not ready:
            raise PrinterError("Update in progress. Try again shortly.")
        return _test_badge(queue, stock)


def _test_badge(queue, stock):
    return print_one(queue, stock, ["TEST  /  NO ACCESS", "Sample Visitor", "Here to see: Front Desk",
                                   "Badge TEST", "Roll " + stock, "BlueBird Kiosk OS"], local_test=True)
