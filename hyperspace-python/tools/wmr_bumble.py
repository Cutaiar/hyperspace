"""Reverb G2 controllers through a USB Bluetooth dongle driven by Bumble, a
Bluetooth host stack in Python, for a Mac whose own Bluetooth cannot pair
them.

macOS's stack runs service discovery before pairing, and a G2 controller
stops answering discovery on a link that is not yet paired. Through the
dongle this host pairs first: it connects the moment a scan finds a
controller in pairing mode (a controller answers a page only for a moment
after it answers a scan), authenticates and encrypts the link, then opens
the two HID channels (L2CAP PSM 0x11 control, 0x13 interrupt) with no
service discovery. A controller that has paired keeps its link key in
`keys` and its name beside it (``<keys>-names.json``); switched on later, it
pages this host and opens the channels itself. A page that arrives while the
dongle is still resetting is lost, and the controller pages again.

    uv run --with bumble==0.0.236 python tools/wmr_probe.py --dongle usb:2357:0604 --list

The dongle must be one macOS leaves alone and Bumble can drive: a Realtek
RTL8761B one such as the TP-Link UB500 (`2357:0604`). Bumble's Realtek driver
loads the chip's firmware, ``rtl8761bu_fw.bin`` and ``rtl8761bu_config.bin``
from linux-firmware's ``rtl_bt/``, from ``~/Library/Application
Support/com.google.bumble/firmware/realtek`` (or ``$BUMBLE_RTK_FIRMWARE_DIR``).
Bumble's ``bumble-rtk-fw-download --single rtl8761bu`` fetches them, but as
packaged in 0.0.236 it imports a top-level ``tools`` module and fails; fetching
the two files into that folder by hand does the same.

A `Link` reads and writes like a hidapi device, so `wmr_probe.Controller`
drives it unchanged; reports wait in a queue, and `Link.arrival` says when the
one just read came in. An input report arrives as a HID DATA input
(``0xA1`` + report), and a write goes out as a DATA output (``0xA2`` +
report) on the interrupt channel.
"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
import time
from pathlib import Path

DONGLE = "usb:2357:0604"
HID_CONTROL_PSM = 0x0011
HID_INTERRUPT_PSM = 0x0013
DATA_INPUT = 0xA1
DATA_OUTPUT = 0xA2
NAME_HINT = "motion controller"
KEYS = Path.home() / "Hyperspace" / "reverb-g2-keys.json"


def output_pdu(report: bytes) -> bytes:
    """A report to the controller as the HID DATA output it travels in."""
    return bytes([DATA_OUTPUT]) + bytes(report)


def input_report(pdu: bytes) -> bytes | None:
    """The report inside a HID DATA input; None for any other message."""
    if len(pdu) < 2 or pdu[0] != DATA_INPUT:
        return None
    return bytes(pdu[1:])


def is_controller(name: str) -> bool:
    return NAME_HINT in name.lower()


class Link:
    """One controller through the dongle, read and written like a hidapi device."""

    def __init__(self, radio: Radio, address: str, name: str):
        self.radio, self.address, self.name = radio, address, name
        self.reports: queue.Queue[tuple[float, bytes]] = queue.Queue()
        self.arrival = 0.0           # when the report `read` last returned arrived (time.monotonic)
        self.connection = None
        self.control = None
        self.interrupt = None
        self.ready = threading.Event()
        self.closed = threading.Event()

    def info(self) -> dict:
        """What `wmr_probe` reads off a hidapi record."""
        return {"product_string": self.name, "manufacturer_string": None, "path": self.address,
                "vendor_id": None, "product_id": None, "serial_number": self.address,
                "bus_type": 2, "usage_page": None, "usage": None, "interface_number": None}

    def on_interrupt(self, pdu: bytes) -> None:
        r = input_report(pdu)
        if r is not None:
            self.reports.put((time.monotonic(), r))

    def read(self, size: int, timeout_ms: int = 0) -> bytes:
        if self.closed.is_set() and self.reports.empty():
            raise OSError("controller disconnected")
        try:
            t, r = self.reports.get(timeout=timeout_ms / 1000) if timeout_ms else self.reports.get_nowait()
        except queue.Empty:
            return b""
        self.arrival = t
        return r[:size]

    def write(self, data: bytes) -> int:
        if self.interrupt is None or self.closed.is_set():
            return -1
        pdu = output_pdu(data)
        self.radio.call(lambda: self.interrupt.write(pdu))
        return len(data)

    def close(self) -> None:
        if self.connection is not None and not self.closed.is_set():
            self.radio.run(self.connection.disconnect(), timeout=3.0)
        self.closed.set()


class Radio:
    """The dongle, on an asyncio loop of its own thread: a scan that pairs
    controllers in pairing mode, and the reconnects of controllers that have
    paired."""

    def __init__(self, transport: str = DONGLE, keys: Path = KEYS, log=print):
        self.transport, self.keys, self.log = transport, keys, log
        self.links: dict[str, Link] = {}
        self.names_file = keys.with_name(f"{keys.stem}-names.json")
        try:
            self.names: dict[str, str] = json.loads(self.names_file.read_text())
        except (OSError, ValueError):
            self.names = {}
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, name="wmr-dongle", daemon=True)
        self._thread.start()
        self.run(self._open(), timeout=20.0)

    def run(self, coro, timeout: float | None = None):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    def call(self, fn) -> None:
        self.loop.call_soon_threadsafe(fn)

    async def _open(self) -> None:
        from bumble import l2cap
        from bumble.device import Device, DeviceConfiguration
        from bumble.transport import open_transport

        self.keys.parent.mkdir(parents=True, exist_ok=True)
        self._hci = await open_transport(self.transport)
        cfg = DeviceConfiguration(name="Hyperspace", classic_enabled=True, le_enabled=False,
                                  keystore=f"JsonKeyStore:{self.keys}")
        self.device = Device.from_config_with_hci(cfg, self._hci.source, self._hci.sink)
        await self.device.power_on()
        for psm in (HID_CONTROL_PSM, HID_INTERRUPT_PSM):
            self.device.create_l2cap_server(l2cap.ClassicChannelSpec(psm), self._on_channel)
        self.log(f"dongle {self.device.public_address} on {self.transport}")

    def bonded(self) -> list[str]:
        """Addresses this dongle holds a link key for."""
        try:
            doc = json.loads(self.keys.read_text())
        except (OSError, ValueError):
            return []
        return sorted({a.split("/")[0] for ns in doc.values() for a in ns})

    def _link_for(self, connection) -> Link:
        address = str(connection.peer_address).split("/")[0]
        link = self.links.get(address)
        if link is None:
            link = self.links[address] = Link(self, address, self.names.get(address, ""))
        if link.connection is not connection:
            link.connection = connection
            link.closed.clear()
            connection.on("disconnection", lambda reason: self._on_gone(link, reason))
        return link

    def _on_gone(self, link: Link, reason: int) -> None:
        self.log(f"{link.name or link.address}: disconnected ({reason})")
        link.closed.set()
        link.control = link.interrupt = None
        link.ready.clear()

    def _remember(self, link: Link) -> None:
        self.names[link.address] = link.name
        self.names_file.write_text(json.dumps(self.names, indent=2))

    async def _name(self, link: Link) -> None:
        try:
            link.name = await asyncio.wait_for(self.device.request_remote_name(link.connection), 5.0)
            self._remember(link)
        except Exception as e:  # noqa: BLE001 - a name is only a label
            link.name = link.address
            self.log(f"{link.address}: no name ({type(e).__name__})")

    def _on_channel(self, channel) -> None:
        channel.on("open", lambda: self._attach(channel))

    def _attach(self, channel) -> None:
        link = self._link_for(channel.connection)
        if channel.psm == HID_CONTROL_PSM:
            link.control = channel
            channel.sink = lambda pdu: None
        else:
            link.interrupt = channel
            channel.sink = link.on_interrupt
        if link.control is not None and link.interrupt is not None:
            if not link.name:
                asyncio.ensure_future(self._name(link))
            link.ready.set()

    async def _pair(self, address, name: str) -> None:
        from bumble import l2cap
        from bumble.core import PhysicalTransport

        connection = await self.device.connect(address, transport=PhysicalTransport.BR_EDR)
        link = self._link_for(connection)
        link.name = name
        self._remember(link)
        await connection.authenticate()
        await connection.encrypt()
        for psm in (HID_CONTROL_PSM, HID_INTERRUPT_PSM):
            channel = await connection.create_l2cap_channel(l2cap.ClassicChannelSpec(psm))
            self._attach(channel)
        self.log(f"{name}: paired, link encrypted, HID channels open")

    async def _find(self, want: int, seconds: float) -> None:
        tried: set[str] = set()
        hits: asyncio.Queue = asyncio.Queue()

        def on_inquiry(address, cod, data, rssi) -> None:
            key = str(address).split("/")[0]
            name = ""
            for v in (getattr(data, "ad_structures", None) or []):
                if isinstance(v[1], bytes) and v[0] in (0x08, 0x09):
                    name = v[1].decode("utf-8", errors="replace")
            if key not in tried and is_controller(name):
                tried.add(key)
                hits.put_nowait((address, name))

        self.device.on("inquiry_result", on_inquiry)
        await self.device.set_scan_enable(inquiry_scan_enabled=False, page_scan_enabled=True)
        await self.device.start_discovery()
        end = time.monotonic() + seconds
        try:
            while sum(link.ready.is_set() for link in self.links.values()) < want:
                left = end - time.monotonic()
                if left <= 0:
                    return
                try:
                    address, name = await asyncio.wait_for(hits.get(), min(left, 0.25))
                except TimeoutError:
                    continue
                await self.device.stop_discovery()
                try:
                    await self._pair(address, name)
                except Exception as e:  # noqa: BLE001 - one failed controller is reported, the scan goes on
                    self.log(f"{name}: pairing failed ({type(e).__name__}: {e})")
                    tried.discard(str(address).split("/")[0])
                await self.device.start_discovery()
        finally:
            self.device.remove_listener("inquiry_result", on_inquiry)
            await self.device.stop_discovery()

    def find(self, want: int = 1, seconds: float = 120.0) -> list[Link]:
        """Wait until `want` controllers are connected with both HID channels
        open: ones in pairing mode are paired from a scan, ones that have
        paired before connect when switched on."""
        self.run(self._find(want, seconds), timeout=seconds + 30)
        deadline = time.monotonic() + 5.0
        ready = [link for link in self.links.values() if link.ready.is_set()]
        while any(not link.name for link in ready) and time.monotonic() < deadline:
            time.sleep(0.05)
        return ready

    def close(self) -> None:
        for link in list(self.links.values()):
            link.close()

        async def shut() -> None:
            await self._hci.close()

        try:
            self.run(shut(), timeout=5.0)
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self._thread.join(2.0)
