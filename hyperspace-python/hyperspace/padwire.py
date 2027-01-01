"""Pads read through GLFW and through libusb: what the program that holds the pads (`padsource`)
imports for every pad that hidapi does not read (`pads.hid`).

GLFW's bundled SDL mapping database misses an Xbox Series pad's Bluetooth-LE GUID, and a runtime
mapping doesn't take on macOS, so a pad is read through the raw joystick API with our own index map,
captured against a real Xbox Series S controller over Bluetooth (fw 5.9.2709.0); it is the same over
USB-C. Buttons 2/5/8/9 are unused gaps on this firmware, and a pad with a Share button reports it at
15 and 19 buttons after it (tools/pad_probe.py): an index with no name is ignored.

Wired Xbox 360 pads (the Afterglow AX.1, 1BAD:F900, and any pad that speaks the 360's USB protocol)
are not HID: macOS has no driver for them, so GLFW never sees one. They are read over libusb
(`UsbPad`): the 20-byte input report decoded into the same indices.

A reader is what `pads.hid.HidPad` is to the program: `latest` its newest frame or None, `send` and
`close`."""

from __future__ import annotations

import atexit
import sys
import threading

import glfw

from .pads import models, sony
from .pads.lanes import HAT_DOWN, HAT_LEFT, HAT_RIGHT, HAT_UP
from .pads.models import CANON, N_CANON, TOUCH

A, B, X, Y = CANON["S"], CANON["E"], CANON["W"], CANON["N"]
LB, RB, VIEW, MENU, GUIDE = CANON["LB"], CANON["RB"], CANON["VIEW"], CANON["MENU"], CANON["GUIDE"]
LSTICK, RSTICK, SHARE = CANON["LSTICK"], CANON["RSTICK"], CANON["SHARE"]

# a Sony pad over USB through GLFW's raw arrays (no hidapi): raw index →
# canonical (the Edge's descriptor: square, cross, circle, triangle, L1,
# R1, L2, R2, create, options, L3, R3, PS, touchpad, mic), and the axes'
# raw order LX LY RX L2 R2 RY as LX LY RX RY LT RT
SONY_GLFW_BUTTONS = {0: X, 1: A, 2: B, 3: Y, 4: LB, 5: RB, 8: VIEW, 9: MENU,
                     10: LSTICK, 11: RSTICK, 12: GUIDE, 13: TOUCH, 14: SHARE}
SONY_GLFW_AXES = (0, 1, 2, 5, 3, 4)

AT_REST = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


def _unwrap(ret) -> list:
    """pyGLFW's raw joystick getters return a (pointer, count) pair."""
    if not ret:
        return []
    ptr, n = ret
    return [ptr[i] for i in range(n)]


# ---- wired Xbox 360 pads over USB ----

# the 360 protocol's interface: vendor class, subclass 0x5D, protocol 1
XINPUT_IFACE = (0xFF, 0x5D, 0x01)

# input report byte 2 / byte 3 bits → our raw button index; byte 2's low
# nibble is the D-pad → our hat bits
_B2_BTN = ((0x10, MENU), (0x20, VIEW), (0x40, LSTICK), (0x80, RSTICK))
_B3_BTN = ((0x01, LB), (0x02, RB), (0x04, GUIDE), (0x10, A), (0x20, B), (0x40, X), (0x80, Y))
_B2_HAT = ((0x01, HAT_UP), (0x02, HAT_DOWN), (0x04, HAT_LEFT), (0x08, HAT_RIGHT))
# the raw layout's width: every named index fits, SHARE's included — a 360
# pad has no Share button, so that one stays 0 in every report it sends
N_BUTTONS = 16

# the "you are player 1" ring: without it a 360 pad blinks all four quarters
LED_PLAYER_1 = bytes((0x01, 0x03, 0x06))


def _stick(lo: int, hi: int, flip: bool = False) -> float:
    v = int.from_bytes(bytes((lo, hi)), "little", signed=True) / 32767.0
    v = max(-1.0, min(1.0, v))
    return -v if flip else v


def decode(report: bytes) -> tuple[list[int], int, list[float]] | None:
    """A 360 pad's input report as (buttons, hat, axes) in this module's raw
    layout; None for any other message (LED and status reports). The
    sticks' Y is flipped to GLFW's sense (up is −1); triggers rest at −1."""
    if len(report) < 14 or report[0] != 0x00 or report[1] != 0x14:
        return None
    b2, b3 = report[2], report[3]
    buttons = [0] * N_BUTTONS
    for byte, table in ((b2, _B2_BTN), (b3, _B3_BTN)):
        for bit, i in table:
            if byte & bit:
                buttons[i] = 1
    hat = 0
    for bit, h in _B2_HAT:
        if b2 & bit:
            hat |= h
    axes = [_stick(report[6], report[7]), _stick(report[8], report[9], flip=True),
            _stick(report[10], report[11]), _stick(report[12], report[13], flip=True),
            report[4] / 127.5 - 1.0, report[5] / 127.5 - 1.0]
    return buttons, hat, axes


def _backend():
    """A libusb backend: the libusb-package wheel's, else a system libusb
    (Homebrew's included). None when there is none."""
    try:
        import libusb_package
        be = libusb_package.get_libusb1_backend()
        if be is not None:
            return be
    except Exception:  # noqa: BLE001, S110 — optional wheel; fall through
        pass
    try:
        import usb.backend.libusb1 as lb
    except ImportError:
        return None
    be = lb.get_backend()
    for path in ("/opt/homebrew/lib/libusb-1.0.dylib", "/usr/local/lib/libusb-1.0.dylib"):
        if be is not None:
            break
        be = lb.get_backend(find_library=lambda _, p=path: p)
    return be


def _xinput_interface(cfg):
    return next((i for i in cfg if (i.bInterfaceClass, i.bInterfaceSubClass,
                                    i.bInterfaceProtocol) == XINPUT_IFACE), None)


def _is_xinput(dev) -> bool:
    try:
        return any(_xinput_interface(cfg) is not None for cfg in dev)
    except Exception:  # noqa: BLE001 — a device that will not describe itself is not ours
        return False


class UsbPad:
    """One wired 360 pad read on its own thread: found (and found again
    after a replug) every RESCAN seconds, configured, its ring set to
    player 1, then read. `latest` is the last decoded report, None with no
    pad; `note` says why there is none. Never raises into the frame loop."""

    RESCAN = 2.0

    def __init__(self, start: bool = True):
        self._lock = threading.Lock()
        self._latest: tuple | None = None
        self._stop = threading.Event()
        self.name = ""
        self.note = ""
        self._thread = threading.Thread(target=self._run, name="usb-pad", daemon=True)
        if start:
            self._thread.start()

    def latest(self):
        with self._lock:
            return self._latest

    def close(self) -> None:
        self._stop.set()

    def _set(self, state) -> None:
        with self._lock:
            self._latest = state

    def _run(self) -> None:
        try:
            import usb.core
            import usb.util
        except ImportError:
            self.note = "usb pad: pyusb is not installed"
            return
        be = _backend()
        if be is None:
            self.note = "usb pad: no libusb found"
            return
        atexit.register(self.close)     # after libusb's own: runs before it
        while not self._stop.is_set():
            try:
                dev = next((d for d in usb.core.find(find_all=True, backend=be) or ()
                            if _is_xinput(d)), None)
            except usb.core.USBError as e:
                self.note, dev = f"usb pad: {e}", None
            if dev is not None:
                try:
                    self._serve(dev, usb)
                except usb.core.USBError as e:
                    if self._stop.is_set() or sys.is_finalizing():
                        return      # libusb torn down under a pending read at exit
                    if self.name:
                        print(f"gamepad: {self.name} gone ({e})", file=sys.stderr)
                    self.note = f"usb pad: {e}"
                finally:
                    self._set(None)
                    self.name = ""
                    usb.util.dispose_resources(dev)
            self._stop.wait(self.RESCAN)

    def _serve(self, dev, usb) -> None:
        try:
            dev.get_active_configuration()
        except usb.core.USBError:   # nobody configured it — macOS never does
            dev.set_configuration()
        intf = _xinput_interface(dev.get_active_configuration())
        if intf is None:
            return
        usb.util.claim_interface(dev, intf.bInterfaceNumber)
        ep_in = next(e for e in intf if e.bEndpointAddress & 0x80)
        ep_out = next((e for e in intf if not e.bEndpointAddress & 0x80), None)
        if ep_out is not None:
            try:
                ep_out.write(LED_PLAYER_1, timeout=200)
            except usb.core.USBError:
                pass            # the ring keeps blinking; input still works
        try:
            self.name = usb.util.get_string(dev, dev.iProduct) or "360 pad"
        except Exception:  # noqa: BLE001 — a name is a nicety
            self.name = "360 pad"
        self.note = ""
        print(f"gamepad: {self.name} over USB", file=sys.stderr)
        while not self._stop.is_set():
            try:
                state = decode(bytes(ep_in.read(32, timeout=100)))
            except usb.core.USBTimeoutError:
                continue
            if state is not None:
                self._set(state)


def frame(buttons: list[int], hat: int, axes: list[float]) -> sony.Frame:
    """A pad's state with nothing past the face: no touchpad, no sensors."""
    return sony.Frame(sony.BT_SIMPLE, buttons, hat, axes)


class WiredPad:
    """The wired 360 pad as a reader (`UsbPad`)."""

    road = transport = "usb"
    model = models.MODELS["x360"]

    def __init__(self, usb: UsbPad | None = None):
        self.usb = usb if usb is not None else UsbPad()

    note = property(lambda self: self.usb.note)
    name = property(lambda self: self.usb.name)

    def latest(self) -> sony.Frame | None:
        state = self.usb.latest()
        return None if state is None else frame(*state)

    def send(self, effects: sony.Effects) -> None:
        pass

    def close(self) -> None:
        self.usb.close()
        if self.usb._thread.is_alive():
            self.usb._thread.join(0.5)      # (a read in flight ends within its 100 ms timeout)


class GlfwPad:
    """GLFW's joystick `jid`, on the thread GLFW is on. A Sony pad reads through its own map."""

    road = "glfw"
    transport = note = ""

    def __init__(self, jid: int, model: models.Model):
        self.jid, self.model = jid, model

    def latest(self) -> sony.Frame | None:
        if not glfw.joystick_present(self.jid):
            return None
        raw = _unwrap(glfw.get_joystick_buttons(self.jid))
        hats = _unwrap(glfw.get_joystick_hats(self.jid))
        ax = _unwrap(glfw.get_joystick_axes(self.jid))
        ours = self.model.family == "sony"
        names = SONY_GLFW_BUTTONS if ours else {i: i for i in CANON.values() if i < TOUCH}
        buttons = [0] * N_CANON
        for i, c in names.items():
            if i < len(raw) and raw[i]:
                buttons[c] = 1
        axes = list(AT_REST) if len(ax) < 6 else [float(ax[i]) for i in (SONY_GLFW_AXES if ours else range(6))]
        return frame(buttons, hats[0] if hats else 0, axes)

    def send(self, effects: sony.Effects) -> None:
        pass

    def close(self) -> None:
        pass


def joysticks() -> dict[int, tuple[str, int | None, int | None]]:
    """GLFW's joysticks there now: index → (name, vendor, product)."""
    out = {}
    for j in range(glfw.JOYSTICK_1, glfw.JOYSTICK_LAST + 1):
        if glfw.joystick_present(j):
            name = glfw.get_joystick_name(j)
            name = name.decode() if isinstance(name, bytes) else str(name or "")
            out[j] = (name, *models.glfw_ids(glfw.get_joystick_guid(j)))
    return out


def start_glfw() -> str:
    """GLFW started on this thread with no window, no menu and no place in the Dock; "" or why not."""
    glfw.init_hint(glfw.COCOA_MENUBAR, glfw.FALSE)
    glfw.init_hint(glfw.COCOA_CHDIR_RESOURCES, glfw.FALSE)
    try:
        return "" if glfw.init() else "GLFW would not start"
    except glfw.GLFWError as e:
        return str(e)
