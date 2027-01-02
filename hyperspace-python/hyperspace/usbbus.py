"""The USB bus as detection looks at it, through libusb's descriptors alone: nothing is claimed or
opened but, for a moment, a device whose serial number is read. [] where libusb cannot be had."""

from __future__ import annotations

from typing import Any


def units() -> list[Any]:
    """Every device on the bus (pyusb's), in libusb's order."""
    try:
        import usb.core
    except ImportError:
        return []
    try:
        import libusb_package
        backend = libusb_package.get_libusb1_backend()
    except Exception:  # noqa: BLE001 — optional wheel: pyusb's own search then
        backend = None
    try:
        return list(usb.core.find(find_all=True, backend=backend) or ())
    except Exception:  # noqa: BLE001 — no backend: no USB bus to look at
        return []


def serial(dev: Any) -> str:
    """A device's serial-number string: a descriptor read, which opens the device for a moment and
    claims no interface, so a sensor another thread holds goes on streaming; "" where it gives none."""
    try:
        import usb.util
        index = int(dev.iSerialNumber)
        return str(usb.util.get_string(dev, index) or "").strip() if index else ""
    except Exception:  # noqa: BLE001 — no serial read: the unit is told by its place
        return ""
