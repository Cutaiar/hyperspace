"""Pads the tests plug in: GLFW's joysticks by index, hidapi's devices and a wired 360, each read by
the program's own reader and borrowed by the pad entries as the app's are (`tools.local_pads`)."""

from __future__ import annotations

from hyperspace import padsource, padwire
from hyperspace.pads import hid
from support.pads_hid import FakeDev
from tools.local_pads import LocalPads


class Joysticks:
    """GLFW's raw joystick API over those plugged in, each at rest: index → its `buttons`, `hats`, `axes`."""

    def __init__(self, monkeypatch, *present: int, guids: dict[int, str | bytes] | None = None):
        self.guids = dict(guids or {})
        self.at: dict[int, Joystick] = {}
        for j in (*present, *self.guids):
            self.at[j] = Joystick()
        g = padwire.glfw
        monkeypatch.setattr(g, "joystick_present", lambda j: j in self.at)
        monkeypatch.setattr(g, "get_joystick_name", lambda j: b"stick %d" % j)
        monkeypatch.setattr(g, "get_joystick_guid", lambda j: self.guids.get(j))
        for what in ("buttons", "hats", "axes"):
            monkeypatch.setattr(g, f"get_joystick_{what}",
                                lambda j, w=what: (getattr(self.at[j], w), len(getattr(self.at[j], w))))


class Joystick:
    def __init__(self):
        self.buttons, self.hats, self.axes = [0] * 20, [0], [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


class Wired:
    """What `padwire.UsbPad` reads, as the test says it."""

    def __init__(self, state=None, note=""):
        self.state, self.note, self.closed, self.name = state, note, 0, ""

    def latest(self):
        return self.state

    def close(self):
        self.closed += 1


class Plugged(LocalPads):
    """The pads plugged in now: GLFW's (`Joysticks`), hidapi's records (`found`) and a wired 360
    (`wired`). `look` is the program's own."""

    def __init__(self, found=(), wired: Wired | None = None, opener=None):
        super().__init__()
        self.found, self.wired = list(found), wired
        self.opener = opener or (lambda info: FakeDev())
        self.readers: list[hid.HidPad] = []
        self.bus = padsource.Bus()
        self.look()

    def _hid(self, info: dict) -> hid.HidPad:
        r = hid.HidPad(info, start=False, opener=self.opener)
        self.readers.append(r)
        return r

    def look(self) -> None:
        self.bus.units, self.bus.hid_ids = {}, set()
        for d in self.found:
            ids = d["vendor_id"], d["product_id"]
            self.bus.hid_ids.add(ids)
            self.bus.units[padsource.hid_unit(d)] = lambda d=d: self._hid(d)
        if self.wired is not None:
            self.bus.units[padsource.wired_unit(0x1BAD, 0xF900)] = lambda: Reader360(self.wired)
        self.offer(padsource.offered(self.bus, True))


class Reader360(padwire.WiredPad):
    def close(self) -> None:
        self.usb.close()

