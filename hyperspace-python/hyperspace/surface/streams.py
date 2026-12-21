"""What a fast feed says of an id that names no param: a source's lanes, an
analyzer's spectrum and its meters. A client subscribes to these ids as it does to a
param's, and is sent each one only when it changed, latest-wins.

- ``<scheme>:<i>``, lane `i` of a lane scheme the client's deck's router
  reads (`Router.feeds`, `Router.labels`): ``lane@<id>:<i>`` an analyzer
  device's band, ``lfo:2``, ``ext:0``. It says ``{"value", "name"}``: the
  lane as a route reads it, None while its source is not live, and its name.
- ``<scheme>:*``, every lane of the scheme: ``{"values", "names"}``, the
  values None while its source is not live.
- ``spectrum@<id>``, analyzer device `id`'s spectrum history
  (`analyzer.Analyzer.history`): ``{"db", "freqs", "seconds"}``, a
  ``float32 [T, F]`` array in dB, oldest column first, its log-spaced
  frequencies in Hz and the seconds it spans. An analyzer keeps its history
  only while some client's feed watches it (`keep_spectra`), so a spectrum
  nobody shows costs nothing. The arrays are the engine's copies, made once
  per change; over a transport they are sent as lists.
- ``engine@pressure``, how pressed the engine's frame is (`gpu.Stages.pressure`:
  its work over its budget, smoothed; 0 idle, 1 a full frame):
  ``{"pressure", "hitches"}``, the second the hitches logged so far. A panel
  in another process slows its own frames by it (`gpu.slowdown`).
- ``meters@<id>``, analyzer device `id`'s meters: ``{"inp", "out", "names",
  "edges"}``, each band's input and output level as its analysis left them
  (0 up to `bands.CEIL`), its name, and its (lo, hi) edges in Hz.

An id is known (`known`) while what it names is there: a lane scheme its
router has a feed or names for, an analyzer the audio engine lists. A lane
whose index is past its scheme's lanes is known and says None.

The surface is duck-typed: the deck's `router`, the surface's `audio` (an
`audio.AudioEngine`, or None: no spectrum)."""

from __future__ import annotations

from typing import Any

from ..analyzer import HIST_S

SPECTRUM = "spectrum@"
METERS = "meters@"
PRESSURE = "engine@pressure"
PRESSURE_PLACES = 2     # the pressure, rounded: what the feed compares and sends
EVERY = "*"
LEVEL_PLACES = 4        # a meter's level, rounded: what the feed compares and sends


def is_stream(sid: str) -> bool:
    """Does `sid` have a stream's form (it may still name nothing)?"""
    return sid == PRESSURE or sid.startswith((SPECTRUM, METERS)) or ":" in sid


def _lane(sid: str) -> tuple[str, int | None] | None:
    """(scheme, index) of a lane id, index None for every lane; None: no lane's form."""
    scheme, sep, at = sid.rpartition(":")
    if not sep or not scheme:
        return None
    if at == EVERY:
        return scheme, None
    return (scheme, int(at)) if at.isascii() and at.isdigit() else None


def _analyzer(surface: Any, sid: str) -> Any:
    """The analyzer device a spectrum or meters id names (an `audio.Listener`), or None."""
    find = getattr(getattr(surface, "audio", None), "analyzer", None)
    head = SPECTRUM if sid.startswith(SPECTRUM) else METERS
    return find(sid[len(head):]) if find is not None else None


def known(surface: Any, deck: Any, sid: str) -> bool:
    if sid == PRESSURE:
        return getattr(surface, "gpu", None) is not None
    if sid.startswith((SPECTRUM, METERS)):
        return _analyzer(surface, sid) is not None
    got = _lane(sid)
    router = getattr(deck, "router", None)
    if got is None or router is None:
        return False
    return router.feeds.get(got[0]) is not None or got[0] in router.labels


def read(surface: Any, deck: Any, sid: str,
         unless: tuple | None = None) -> tuple[tuple, dict[str, Any] | None] | None:
    """What a feed says of stream `sid` now: (what it compares, what it
    sends); None while what it names is not there. What it sends is None
    when what it compares is `unless`: a spectrum is copied only once a
    change."""
    if sid == PRESSURE:
        g = getattr(surface, "gpu", None)
        if g is None:
            return None
        key = (round(float(g.stages.pressure), PRESSURE_PLACES), len(g.stages.hitches))
        return key, {"pressure": key[0], "hitches": key[1]}
    if sid.startswith(SPECTRUM):
        lst = _analyzer(surface, sid)
        if lst is None:
            return None
        chain = lst.chain
        key = (id(chain), getattr(chain, "columns", None))
        if key == unless:
            return key, None
        db, freqs = chain.history()
        return key, {"db": db, "freqs": freqs.copy(), "seconds": HIST_S}
    if sid.startswith(METERS):
        lst = _analyzer(surface, sid)
        return None if lst is None else _meters(lst.chain, unless)
    got = _lane(sid)
    if got is None or not known(surface, deck, sid):
        return None
    scheme, i = got
    router = deck.router
    vec = router.feeds.get(scheme)
    names = list(router.labels.get(scheme) or ())
    if i is None:
        values = None if vec is None else [round(float(v), 6) for v in vec]
        return (None if values is None else tuple(values), tuple(names)), \
            {"values": values, "names": names}
    value = None if vec is None or i >= len(vec) else round(float(vec[i]), 6)
    name = names[i] if i < len(names) else None
    return (value, name), {"value": value, "name": name}


def _meters(chain: Any, unless: tuple | None = None) -> tuple[tuple, dict[str, Any] | None]:
    """An analysis's meters: (what the feed compares, what it sends), the
    second None when the first is `unless`. The names and edges move only
    with the band set's shape (`layout_version`)."""
    n = chain.n
    inp = tuple(round(float(v), LEVEL_PLACES) for v in chain.inp[:n])
    out = tuple(round(float(v), LEVEL_PLACES) for v in chain.out[:n])
    key = (inp, out, id(chain), getattr(chain, "layout_version", None))
    if key == unless:
        return key, None
    edges = [[float(lo), float(hi)] for lo, hi in (chain.edges(i) for i in range(n))]
    return key, {"inp": list(inp), "out": list(out), "names": list(chain.band_names),
                 "edges": edges}


def keep_spectra(surface: Any, watched: set[str]) -> None:
    """Once a frame and on each subscription: each listed analyzer keeps its
    spectrum history while a spectrum id among `watched` names it, and stops
    otherwise."""
    listed = getattr(getattr(surface, "audio", None), "listed", None)
    if listed is None:
        return
    for lst in listed():
        lst.chain.show_history = f"{SPECTRUM}{lst.id}" in watched
