"""The audio engine's source as the AUDIO page shows it, and the verb that
plays a file.

`read(audio)` is what the page draws: whether a source is on and of which
``mode`` (``mic``, ``file``, ``mix``), its words (``label``) and rate in Hz,
its ``error``, whether input devices are listed and how many channels the
chosen one has, a file's ``playing``, ``position`` and ``duration`` in
seconds, and while the videos' sound is the source, the media mixer's
``mixer`` state (``failed``, its words ``state``, ``playing``). Cheap enough
to read a frame.

``play_file`` (``file``: a path), named by no id: the audio engine plays the
file as its source (`AudioEngine.start_file`), looping; a file it cannot
decode or play is refused at landing in the engine's words, which are also
its ``error``. A batch of its own, no undo step (a source is no param), the
``panel`` role's alone.

Duck-typed over the audio engine; imports the package's `refusal`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .refusal import BAD_VALUE, REFUSED, Refusal


def read(audio: Any) -> dict[str, Any] | None:
    """The source as the AUDIO page shows it (see the module); None with no audio engine."""
    if audio is None:
        return None
    on = bool(getattr(audio, "on", False))
    mx = getattr(audio, "_mixer", None)
    mode = getattr(audio, "mode", None)
    file = mode == "file"
    return {
        "on": on,
        "mode": mode,
        "label": str(getattr(audio, "label", "") or ""),
        "rate": float(getattr(audio, "rate", getattr(audio, "sr", 0.0)) or 0.0),
        "error": str(getattr(audio, "error", "") or ""),
        "devices": bool(getattr(audio, "devices", None)),
        "channels": int(getattr(audio, "device_channels", 1) or 1),
        "playing": bool(getattr(audio, "playing", False)),
        "position": float(audio.position()) if file else 0.0,
        "duration": float(audio.duration()) if file else 0.0,
        "mixer": None if mode != "mix" or mx is None else {
            "failed": bool(getattr(mx, "failed", False)), "state": str(getattr(mx, "state", "")),
            "playing": bool(getattr(mx, "playing", 0))},
    }


def check(audio: Any, cmd: Any) -> Callable[[], dict[str, Any]] | Refusal:
    """``play_file`` checked: its landing, or why not."""
    if audio is None or not hasattr(audio, "start_file"):
        return Refusal(REFUSED, "there is no audio engine to play a file")
    path = cmd.args["file"]
    if not isinstance(path, str) or not path.strip():
        return Refusal(BAD_VALUE, f"play_file names a file by its path, not {path!r}")

    def land() -> dict[str, Any]:
        if not audio.start_file(path):
            raise RuntimeError(audio.error or f"{path}: not played")
        return {"verb": "play_file", "file": path, "label": str(getattr(audio, "label", ""))}
    return land
