"""Fake Joy-Con hidapi devices, report builders and a Joy-Con wired
through hid and gamepad.Pad."""

import struct

import hyperspace.gamepad as gp
from hyperspace.pads import hid, nintendo

JOYCON_L = {"path": b"jc-l", "vendor_id": 0x057E, "product_id": 0x2006, "serial_number": "aa",
            "usage_page": 1, "usage": 5, "bus_type": 2}
JOYCON_R = {**JOYCON_L, "path": b"jc-r", "product_id": 0x2007}

def pack3(a: int, b: int) -> bytes:
    """Two 12-bit values in three bytes, as the sticks and the flash pack them."""
    return bytes((a & 0xFF, ((a >> 8) & 0x0F) | ((b & 0x0F) << 4), (b >> 4) & 0xFF))


def full_report(b3=0, b4=0, b5=0, lstick=(2048, 2048), rstick=(2048, 2048), battery=0x80,
                accel=(0, 0, 4096), gyro=(0, 0, 0), timer=7) -> bytes:
    r = bytearray(49)
    r[0], r[1], r[2] = nintendo.REPORT_FULL, timer, battery
    r[3], r[4], r[5] = b3, b4, b5
    r[6:9] = pack3(*lstick)
    r[9:12] = pack3(*rstick)
    for k in range(3):
        struct.pack_into("<6h", r, 13 + 12 * k, *accel, *gyro)
    return bytes(r)


def spi_reply(addr: int, data: bytes) -> bytes:
    r = bytearray(49)
    r[0], r[13], r[14] = nintendo.REPORT_REPLY, nintendo.SPI_ACK, nintendo.SUB_SPI_READ
    struct.pack_into("<IB", r, 15, addr, len(data))
    r[20:20 + len(data)] = data
    return bytes(r)


# a left stick's factory record: above (1500, 1400), centre (2000, 2100), below (1300, 1600)
L_FACTORY = pack3(1500, 1400) + pack3(2000, 2100) + pack3(1300, 1600)
# an IMU record: accel origin (10, -20, 30) sens 16384; gyro origin (5, -5, 0) sens 13371
IMU = struct.pack("<12h", 10, -20, 30, 16384, 16384, 16384, 5, -5, 0, 13371, 13371, 13371)


class FakeJoyCon:
    """A Joy-Con over hidapi: silent until the mode is set, answers SPI
    reads from `flash`, then streams `reports`."""

    def __init__(self, flash=None, reports=(), answer=True, deaf=()):
        self.flash = flash if flash is not None else {
            nintendo.SPI_STICK_L_FACTORY: L_FACTORY, nintendo.SPI_IMU_FACTORY: IMU}
        self.queue: list[bytes] = []
        self.reports = list(reports)
        self.writes: list[bytes] = []
        self.mode = None
        self.answer = answer            # False: the flash never answers
        self.deaf = dict(deaf)          # subcommand → how many sends it ignores before acking

    def read(self, n, timeout=0):
        if self.queue:
            return list(self.queue.pop(0)[:n])
        if self.mode == nintendo.FULL_MODE and self.reports:
            return list(self.reports.pop(0)[:n])
        return []

    def write(self, data):
        d = bytes(data)
        self.writes.append(d)
        if d[0] != nintendo.OUT_ID:
            return len(d)
        cmd, args = d[10], d[11:]
        if self.deaf.get(cmd, 0) > 0:
            self.deaf[cmd] -= 1
            return len(d)
        if cmd == nintendo.SUB_SPI_READ:
            if self.answer:
                addr, n = struct.unpack_from("<IB", args, 0)
                data = self.flash.get(addr, b"\xff" * n)
                self.queue.append(spi_reply(addr, bytes(data[:n]).ljust(n, b"\xff")))
            return len(d)
        if cmd == nintendo.SUB_MODE:
            self.mode = args[0]
        ack = bytearray(49)
        ack[0], ack[13], ack[14] = nintendo.REPORT_REPLY, nintendo.ACK, cmd
        self.queue.append(bytes(ack))                 # every subcommand is acknowledged
        return len(d)

    def get_feature_report(self, rid, n):
        return []

    def close(self):
        pass


def stepped(info, dev) -> hid.HidPad:
    r = hid.HidPad(info, start=False, opener=lambda i: dev)
    r._calibrate(dev)
    return r


def joycon_pad(reports=None) -> tuple[gp.Pad, hid.HidPad]:
    dev = FakeJoyCon(reports=reports if reports is not None else [full_report()] * 40)
    reader = stepped(JOYCON_L, dev)
    pad = gp.Pad(hid=True, controller="joycon-l")
    pad.claims = gp.Claims()
    pad.claims.hub = hid.HidHub(start=False, enumerate_=lambda v, p: [], start_readers=False)
    pad.claims.hub.readers[JOYCON_L["path"]] = reader
    pad.attach(pad.claims, role="joy")
    return pad, reader
