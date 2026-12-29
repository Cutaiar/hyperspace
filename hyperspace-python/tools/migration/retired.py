"""The retired effect files (Hue cycle): their specs, by name.

No build draws them. An old loadable patch's depths onto one are measured
against its spec (`retaper.retaper_depths`) before the ladder retires it
(`graphmigrate.retire_hue_cycle`), so the files live here, beside the
steps that read them, and not in the app's shader folder.
"""

from __future__ import annotations

from pathlib import Path

from hyperspace.fx import EffectSpec, SpecError, parse

DIR = Path(__file__).resolve().parent / "retired"
_SPECS: dict[str, EffectSpec] = {}


def specs() -> dict[str, EffectSpec]:
    """The retired effect files' specs, by name, parsed once."""
    if not _SPECS:
        for p in sorted(DIR.glob("*.glsl")):
            try:
                _SPECS[p.stem] = parse(p.stem, p.read_text())
            except (OSError, SpecError):
                continue
    return dict(_SPECS)


def with_retired(files: dict) -> dict:
    """`files` (effect specs by name) and the retired ones; a shipped file of a
    retired name wins."""
    return {**specs(), **files}
