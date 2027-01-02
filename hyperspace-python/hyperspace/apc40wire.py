"""The APC40's side of the cable: its modes, what puts it in one, what a power cycle does to it,
and its rings' styles, as MIDI messages. Only the program that holds the port reads this
(`midisource`); the numbers are `apc40spec`'s.

On open the device is put in Alternate Ableton Live mode (0x42): every button is momentary, no
local banking, and every LED (button colours and the knob rings) is host-controlled. On close it
is returned to generic mode, so it behaves as a plain controller for the next program."""

from __future__ import annotations

import mido

from .apc40spec import (
    CC_CUE,
    DEVICE_KNOBS,
    LAYOUT,
    N_ACTIVATOR,
    N_ARM,
    N_CLIP,
    N_CLIPTRACK,
    N_DEV_L,
    N_DEV_R,
    N_DEVICE_ON,
    N_METRO,
    N_NUDGE_M,
    N_PAN,
    N_SEND_A,
    N_SEND_B,
    N_SEND_C,
    N_SOLO,
    RING_OFF,
    TRACK_KNOBS,
)

MODE_GENERIC, MODE_LIVE, MODE_LIVE_ALT = 0x40, 0x41, 0x42


def _mode(mode: int) -> mido.Message:
    # F0 47 <dev 7F> 73 60 00 04 <mode> <host version: maj min fix> F7
    return mido.Message("sysex", data=[0x47, 0x7F, 0x73, 0x60, 0x00, 0x04, mode, 1, 0, 0])


def enter() -> list[mido.Message]:
    return [_mode(MODE_LIVE_ALT)]


def leave() -> list[mido.Message]:
    msgs = [mido.Message("note_on", channel=ch, note=n, velocity=0)
            for ch in range(8) for n in range(N_ARM, N_CLIP[-1] + 1)]
    msgs += [mido.Message("note_on", channel=0, note=n, velocity=0)
             for n in range(N_CLIPTRACK, N_NUDGE_M + 1)]
    msgs += [mido.Message("control_change", channel=0, control=n + 8, value=RING_OFF)
             for n in (*DEVICE_KNOBS, *TRACK_KNOBS)]
    return [*msgs, _mode(MODE_GENERIC)]


# A desk that fell back to Generic mode.
# The APC40 starts in Mode 0 whenever it powers up ("The unit defaults to
# Mode 0 on startup", Akai rev 1), and a power cycle under a running app
# can keep the port, so the intro `enter` sends at connect is not sent
# again. In Mode 0 ("Mode 0 Button Type", Akai's inbound table) ACTIVATOR,
# SOLO, RECORD ARM, CLIP/TRACK, DEVICE ON/OFF, ◀ ▶, PAN and SEND A–C are
# toggles the device keeps (one message a press: note-on turning on,
# note-off turning off; a light the host sends sets that state), TRACK
# SELECTION and MASTER send nothing, and the device knobs and the eight
# device buttons send on the channel of the track the device selected
# itself. In Mode 2 every button is momentary and those send on channel 0.
# `fell_back` names the messages Mode 2 never sends — midi.py then sends
# the intro again; `in_channel` reads a device button on any channel as
# the one button it is.
MODE0_TOGGLES = frozenset({N_ARM, N_SOLO, N_ACTIVATOR, N_CLIPTRACK, N_DEVICE_ON, N_DEV_L,
                           N_DEV_R, N_PAN, N_SEND_A, N_SEND_B, N_SEND_C})
DEVICE_BUTTONS = range(N_CLIPTRACK, N_METRO + 1)     # banked by track in Mode 0 only


def fell_back(kind: str, channel: int, number: int, on: bool, held: bool) -> bool:
    """Is this message one the device sends only in Generic mode? A device
    knob or device button on a channel other than 0, or on a Mode-0 toggle
    a note-off with no press held (a release of nothing) or a note-on while
    its last press is still held (a second press with no release). `held`:
    a press on this control is waiting for its release. A button held down
    across a launch or a reconnect reads as one too; the cost is one more
    intro, which changes nothing in Mode 2."""
    if kind == "cc":
        return number in DEVICE_KNOBS and channel != 0
    if kind != "note":
        return False
    if number in DEVICE_BUTTONS and channel != 0:
        return True
    return number in MODE0_TOGGLES and on == held


def in_channel(kind: str, channel: int, number: int) -> int:
    """The channel a message is read on: a device button's is 0, whatever
    track a Mode-0 device had selected (Mode 2 sends them on 0; the map's
    rows name 0). Everything else keeps its own."""
    return 0 if kind == "note" and number in DEVICE_BUTTONS else channel


def ring_setup(channel: int, cc: int, style: int) -> list[mido.Message]:
    """Messages that put a knob's ring in a style (0 turns it off)."""
    if cc in DEVICE_KNOBS or cc in TRACK_KNOBS:
        return [mido.Message("control_change", channel=channel, control=cc + 8, value=style)]
    return []


def controls() -> list[tuple[str, int, int, bool]]:
    """Every control the device has, in its layout's order: its kind, channel and number, and
    whether it turns without end and says how far."""
    out = []
    for c in LAYOUT:
        kind, channel, number = c.source.split(":")
        out.append((kind, 0 if channel == "*" else int(channel), int(number),
                    kind == "cc" and int(number) == CC_CUE))
    return out
