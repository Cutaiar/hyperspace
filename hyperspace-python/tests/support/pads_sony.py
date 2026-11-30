"""DualSense report builders and byte vectors the Sony pad tests share."""

import struct

from hyperspace.pads import sony

# §8: the hid-tools DualSense calibration dump (USB form, no CRC)
CALIBRATION = bytes.fromhex(
    "05ffff f2ff 0400 9d22 5edd 9222 52dd ba22 51dd 1c02 1c02 fb1f 05e0 831f 99df 0720 fcdf"
    " 0500 0000 0000".replace(" ", ""))
# §8: firmware info, its last four bytes a real BT feature CRC (seed 0xA3)
FIRMWARE = bytes.fromhex(
    "20 41 75 67 20 31 38 20 32 30 32 30 30 36 3a 32 30 3a 32 39 03 00 04 00 13 03 00 00"
    " 1e 00 00 01 41 0a 00 00 00 00 00 00 00 00 00 00 04 02 00 00 2a 00 01 00 06 00 01 00"
    " 06 00 00 00 98 d8 b3 b7".replace(" ", ""))


def usb_report(**set_bytes) -> bytearray:
    """A USB 0x01 report with the sticks centred, the hat released and
    both touch points up; `set_bytes` {payload offset: value}."""
    r = bytearray(64)
    r[0] = 0x01
    p = memoryview(r)[1:]
    p[0:4] = b"\x80\x80\x80\x80"
    p[7] = 0x08
    p[32] = 0x80
    p[36] = 0x80
    for k, v in set_bytes.items():
        p[int(k[1:])] = v
    return r


def bt_report(payload: bytes, tag: int = 0x01) -> bytes:
    r = bytearray(78)
    r[0], r[1] = 0x31, tag
    r[2:2 + len(payload)] = payload[:72]
    struct.pack_into("<I", r, 74, sony.crc32(sony.BT_INPUT_SEED, r[:74]))
    return bytes(r)
