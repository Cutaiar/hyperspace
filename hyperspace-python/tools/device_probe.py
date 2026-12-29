"""Print every device this Mac sees, as the device catalog reads it.

    uv run python tools/device_probe.py                 # JSON on stdout
    uv run python tools/device_probe.py --out probe.json

Plug in every device first. Each bus is asked once, read-only: nothing is
opened for longer than a descriptor read, and nothing is written but `--out`.

- **midi**: every input and output port name (mido).
- **audio**: every CoreAudio device with inputs, and how many (sounddevice).
- **usb**: every USB device's vendor and product ids, its bcdDevice, and its
  maker, product and serial strings where the device gives them (pyusb, with
  the libusb that `libusb-package` bundles). A device with an XInput
  interface is also a pad (a wired Xbox 360 pad).
- **pad**: every HID game controller (hidapi) and every joystick GLFW sees,
  by name and USB id.
- **camera**: every video capture device (AVFoundation).
- **display**: every monitor GLFW sees, by name.

Each unit is a line of `found`: the unit as the catalog's `Found` reads it
(`found`), what else the bus said (`seen`), and the model and role the
catalog gives it today (`model`, `role`; null for a USB device no model
knows). A bus that cannot be asked here is a line of `notes`, and the rest
go on. `found` and `model` are the format of
`tests/fixtures/devices/found.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyperspace import devicecatalog as cat

SCHEMA = "hyperspace.device-probe/1"
XINPUT_IFACE = (0xFF, 0x5D, 0x01)       # class, subclass, protocol of an Xbox 360 pad's input
GAME_USAGES = {(0x01, 0x04), (0x01, 0x05)}   # HID usage page 1: joystick, game pad
GLFW_JOYSTICKS = 16


def midi() -> Iterator[tuple[cat.Found, dict]]:
    import mido
    ins, outs = mido.get_input_names(), mido.get_output_names()
    for name in dict.fromkeys([*ins, *outs]):
        yield cat.Found(cat.MIDI, name), {"input": name in ins, "output": name in outs}


def audio() -> Iterator[tuple[cat.Found, dict]]:
    import sounddevice as sd
    for d in sd.query_devices():
        n = int(d.get("max_input_channels", 0))
        if n > 0:
            yield cat.Found(cat.AUDIO, str(d["name"]), inputs=n), {
                "outputs": int(d.get("max_output_channels", 0)),
                "rate": float(d.get("default_samplerate", 0.0))}


def _string(usb_util, dev, index: int) -> str:
    if not index:
        return ""
    try:
        return str(usb_util.get_string(dev, index) or "")
    except Exception:  # noqa: BLE001 — a device that will not say is still listed
        return ""


def _xinput(dev) -> bool:
    try:
        return any((i.bInterfaceClass, i.bInterfaceSubClass, i.bInterfaceProtocol) == XINPUT_IFACE
                   for cfg in dev for i in cfg)
    except Exception:  # noqa: BLE001 — a device that will not describe itself is not a pad
        return False


def usb() -> Iterator[tuple[cat.Found, dict]]:
    import usb.core
    import usb.util
    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
    except ImportError:
        backend = None
    for dev in usb.core.find(find_all=True, backend=backend) or ():
        product = _string(usb.util, dev, dev.iProduct)
        seen = {"bcd": f"{dev.bcdDevice:04x}", "maker": _string(usb.util, dev, dev.iManufacturer),
                "product": product}
        serial = _string(usb.util, dev, dev.iSerialNumber)
        yield cat.Found(cat.USB, product, dev.idVendor, dev.idProduct, serial), seen
        if _xinput(dev):
            yield cat.Found(cat.PAD, product, dev.idVendor, dev.idProduct, serial,
                            traits=frozenset({cat.XINPUT})), {"road": "usb"}


def hid_pads() -> Iterator[tuple[cat.Found, dict]]:
    import hid
    for d in hid.enumerate():
        if (d.get("usage_page"), d.get("usage")) not in GAME_USAGES:
            continue
        yield cat.Found(cat.PAD, str(d.get("product_string") or ""), int(d["vendor_id"]),
                        int(d["product_id"]), str(d.get("serial_number") or "")), {
            "road": "hid", "maker": str(d.get("manufacturer_string") or ""),
            "bus_type": d.get("bus_type")}


def _glfw():
    import glfw
    if not glfw.init():
        raise RuntimeError("GLFW would not start (no display?)")
    return glfw


def glfw_pads() -> Iterator[tuple[cat.Found, dict]]:
    from hyperspace.pads import models
    glfw = _glfw()
    for j in range(GLFW_JOYSTICKS):
        if not glfw.joystick_present(j):
            continue
        guid = glfw.get_joystick_guid(j)
        guid = guid.decode() if isinstance(guid, bytes) else guid
        name = glfw.get_joystick_name(j)
        name = name.decode() if isinstance(name, bytes) else str(name or "")
        vid, pid = models.glfw_ids(guid)
        yield cat.Found(cat.PAD, name, vid, pid), {
            "road": "glfw", "guid": guid, "gamepad": bool(glfw.joystick_is_gamepad(j))}


def displays() -> Iterator[tuple[cat.Found, dict]]:
    glfw = _glfw()
    for m in glfw.get_monitors() or ():
        name = glfw.get_monitor_name(m)
        name = name.decode() if isinstance(name, bytes) else str(name or "")
        mode = glfw.get_video_mode(m)
        yield cat.Found(cat.DISPLAY, name), {"size": [mode.size.width, mode.size.height]}


def cameras() -> Iterator[tuple[cat.Found, dict]]:
    import AVFoundation as avf
    for d in avf.AVCaptureDevice.devicesWithMediaType_(avf.AVMediaTypeVideo) or ():
        yield cat.Found(cat.CAMERA, str(d.localizedName())), {"id": str(d.uniqueID())}


BUSES = (("midi", midi), ("audio", audio), ("usb", usb), ("hid pads", hid_pads),
         ("glfw pads", glfw_pads), ("cameras", cameras), ("displays", displays))


def line(found: cat.Found, seen: dict) -> dict:
    """One unit: as found, what else was seen, and the model and role it is today."""
    model = cat.recognise(found)
    return {"found": found.to_json(), "seen": seen, "model": model.id if model else None,
            "role": cat.role_of(model, found) if model else None}


def probe() -> dict:
    """Every bus asked; one that cannot be asked is a note."""
    found: list[dict] = []
    notes: list[str] = []
    for what, ask in BUSES:
        try:
            found.extend(line(f, seen) for f, seen in ask())
        except Exception as e:  # noqa: BLE001 — a bus that cannot be asked says why and the rest go on
            notes.append(f"{what}: {type(e).__name__}: {e}")
    return {"schema": SCHEMA, "platform": sys.platform, "found": found, "notes": notes}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, help="write the JSON here as well as to stdout")
    args = ap.parse_args(argv)
    text = json.dumps(probe(), indent=1, ensure_ascii=False) + "\n"
    sys.stdout.write(text)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
