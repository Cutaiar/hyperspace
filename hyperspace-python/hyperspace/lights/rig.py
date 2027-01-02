"""This Mac's lighting rig: the ``lights`` namespace of ``machine.json``, links
by name. The panel writes it and the lights program (`source`) reads it; the
engine only asks whether there is one. The program says how each link is doing
in `STATUS`, beside it."""

from __future__ import annotations

import contextlib
import json
import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .. import machinestore
from . import spec

STATUS = "lights.status.json"
CLIENT = "lights"       # the lights program's name as a client, which the engine keeps on the deck on air


def read(machine: Path) -> dict[str, dict[str, Any]]:
    """Every link's saved form by name, as the file has it; never raises."""
    got = machinestore.read(machine, machinestore.LIGHTS).get("links")
    if not isinstance(got, Mapping):
        return {}
    return {str(k): dict(v) for k, v in got.items() if isinstance(v, Mapping)}


def write(machine: Path, links: Mapping[str, Mapping[str, Any]]) -> None:
    """The rig replaced by `links`, each checked (`spec.link`): ValueError says
    which is wrong and nothing is written."""
    made = max(_made(machine), _highest(read(machine)), _highest(links))
    docs = {}
    for name, entry in links.items():
        try:
            docs[name] = spec.link(entry).doc()
        except ValueError as e:
            raise ValueError(f"{name}: {e}") from e
    machinestore.write(machine, machinestore.LIGHTS, {"links": docs, "made": made})


def new_name(machine: Path) -> str:
    """A name no link of this rig has had: routes hold an input's channels by
    its link's name, so a new link must not answer to an old one's."""
    return f"link{max(_made(machine), _highest(read(machine))) + 1}"


def _made(machine: Path) -> int:
    got = machinestore.read(machine, machinestore.LIGHTS).get("made")
    return got if isinstance(got, int) else 0


def _highest(links: Mapping[str, object]) -> int:
    return max((int(m[1]) for name in links if (m := re.fullmatch(r"link(\d+)", name))), default=0)


def say(machine: Path, status: Mapping[str, str]) -> None:
    tmp = machine / f".{STATUS}.{os.getpid()}"
    with contextlib.suppress(OSError):
        tmp.write_text(json.dumps(dict(status)))
        tmp.replace(machine / STATUS)


def status(machine: Path) -> dict[str, str]:
    """Each link's last word, {} before the program has said any."""
    try:
        got = json.loads((machine / STATUS).read_text())
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in got.items()} if isinstance(got, dict) else {}
