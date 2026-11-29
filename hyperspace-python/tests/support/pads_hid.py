"""Fake hidapi devices and a stepped reader for the hid road tests."""

from hyperspace.pads import hid
from support.pads_sony import CALIBRATION, FIRMWARE

EDGE = {"path": b"edge-1", "vendor_id": 0x054C, "product_id": 0x0DF2, "serial_number": "e1",
        "usage_page": 1, "usage": 5, "bus_type": 1}


class FakeDev:
    """A hidapi device: reports to read, features to answer, writes kept."""

    def __init__(self, reports=(), features=None, refuse=()):
        self.reports = list(reports)
        self.features = features if features is not None else {0x05: CALIBRATION, 0x20: FIRMWARE}
        self.writes: list[bytes] = []
        self.refuse = set(refuse)        # USB output lengths that raise

    def read(self, n, timeout=0):
        return list(self.reports.pop(0)[:n]) if self.reports else []

    def get_feature_report(self, rid, n):
        return list(self.features.get(rid, b""))

    def write(self, data):
        if len(data) in self.refuse:
            raise OSError("refused")
        self.writes.append(bytes(data))
        return len(data)

    def close(self):
        pass


def stepped(info, dev) -> hid.HidPad:
    """A reader whose thread is not started: the test steps it."""
    r = hid.HidPad(info, start=False, opener=lambda i: dev)
    r._calibrate(dev)
    return r
