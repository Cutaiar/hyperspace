"""What a player is on: a duty, on air or off air (`players`).

A leaf of constants: the standard library only, so the panel names a duty
without the players' file behind it."""

from __future__ import annotations

from enum import StrEnum


class Duty(StrEnum):
    """What a player is on. A `StrEnum`, so one from before a hot reload is
    still equal to the reloaded class's."""

    ON_AIR = "on_air"
    OFF_AIR = "off_air"
