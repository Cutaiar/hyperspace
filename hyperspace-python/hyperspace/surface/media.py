"""The media channels, their bins, the media folder, the live feeds, NDI both
ways and the recorder, as a client reads and edits them, through
`Channels`', `MediaFolder`'s, the device registry's, `publish`'s and
`Recorder`'s own calls.

The reads:

- `channels(surface, by)`: each channel of the client's deck, its bin, the
  cell its slot is on, its source's status and playhead, the ids its bin
  names that this Mac lacks (`Channels.missing_by_channel`), whether the
  loaded graph keys it (black is clear) and its node's and its key's
  names.
- `sound(surface, by)`: the media mixer's line and whether it warns.
- `files(surface, by, since)`: the folder's last scan, its stills and
  clips (id, kind, status, mtime) under a key that moves when the scan does;
  with `since` that key, no entries (the client's copy stands).
- `feeds(surface, by)`: the live feeds (the resolver's built-ins first,
  then the devices'), each id and status, and whether this Mac looks for
  NDI senders.
- `outputs(surface, by)`: each output this Mac may send over NDI, the name
  it sends under and its publisher's line.
- `recorder(surface, by)`: the recorder's preset, sound and line.
- `take_copy(surface, by)`: the client's copy to the shared folder,
  running or (once, then forgotten) landed or failed.

The verbs (`commands.MEDIA_VERBS`), the ``panel`` role's alone:

- ``bin_add``: channel `id`'s cell ``at`` holds ``source`` (an id), or
  ``file`` (a path, put on the folder's books first, `MediaFolder.add_file`);
  ``bin_remove``: that cell emptied. Each lands through `Channels.assign`,
  and may share a batch with other bin verbs and ``set``s (a drop's files
  and the slot cued on the last): the batch is one undo step on the deck's
  stack, pushed as a load, whose marks carry the bins.
- ``file_add``: the file at path `id` on the folder's books (listed under
  This Mac); no undo step.
- ``copy_shared``: file `id` copied into the shared folder on the media
  pool (`MediaFolder.copy_to_shared`); `take_copy` says how it went.
- ``find_ndi``: this Mac looks for NDI senders, ``on`` or not: the app's own
  ``ndi`` receiver (`detected.OWN`) on or off in this Mac's settings
  (`devicesettings.keep`, ``devices.ndi.enabled``), and the devices read again.
- ``send_ndi``: output `id` (its number) sends over NDI, ``on`` or not
  (`publish.ask_ndi`); the next frame makes it so.
- ``send_syphon``: output `id` publishes as a Syphon server, ``on`` or not
  (`publish.ask_syphon`), this Mac's choice kept in its store's ``output``
  namespace for the next launch; the next frame makes it so.
- ``record_as``: the recorder's ``preset`` and or ``audio`` for the next
  recording (`Recorder.choose`).

All but the bin verbs and ``file_add`` are a batch of their own; none but
the bin verbs is an undo step.

Pictures by name (`pictures`): kind ``channel``, channel `id`'s picture as
its deck's renderer read it this frame (`Renderer.media_shown`), asked for
by `ask` (`Renderer.media_watch`); kind ``thumb``, source `id`'s thumbnail
from the folder, decoded on the media pool once per (id, mtime), at most
`DECODES` at a time, and handed to the renderer at most `UPLOADS` an ask
(`Renderer.ui_upload`), the least recently asked let go past `THUMBS_KEPT`.

The app hands the surface its folder, device registry, outputs, recorder, audio
engine and home (`Surface.folder` …); a surface of one deck and none
handed over reads the deck's own.

Imports `media` and `graph`'s names; the surface is duck-typed."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from concurrent.futures import Future
from typing import Any

from .. import devicesettings, undo
from ..graph import channel_name, key_state_id
from ..media import ids, pool, publish, record
from ..media.channels import BIN
from .clients import PANEL
from .refusal import BAD_VALUE, BUSY, NOTHING, REFUSED, ROLE, Refusal

BIN_VERBS = ("bin_add", "bin_remove")
NDI_ROLE = "ndi"          # the app's own NDI receiver (`detected.OWN`)
SHOWN = ("still", "video")       # the folder's kinds a library lists
THUMBS_KEPT = 512                # decoded thumbnails held for the renderer
DECODES = 4                      # thumbnail decodes on the media pool at once, at most
UPLOADS = 4                      # thumbnails handed to the renderer an ask, at most
NO_SHARED = "no shared folder: set library.path in machine.json"

Landing = Callable[[], dict[str, Any]]


# ---- what the media verbs and reads reach ----

def handle(surface: Any, deck: Any, name: str) -> Any:
    """The app's `name` handed to the surface, else the deck's own."""
    got = getattr(surface, name, None)
    return got if got is not None else getattr(deck, name, None)


def channels_of(deck: Any) -> Any:
    """`deck`'s channels (`Channels`): its registry's, else its loaded patch's,
    else its own."""
    for got in (getattr(getattr(deck, "reg", None), "media", None),
                getattr(getattr(deck, "loaded_patch", None), "media", None),
                getattr(deck, "media", None)):
        if got is not None:
            return got
    return None


def _panel_only(by: Any, what: str) -> Refusal | None:
    if by.role != PANEL:
        return Refusal(ROLE, f"a {by.role} client may not read {what}")
    return None


# ---- the reads ----

def channels(surface: Any, by: Any) -> dict[str, Any] | Refusal:
    """Each channel of `by`'s deck as a channel's editor shows it."""
    deck = surface.deck_of(by)
    state = channels_of(deck)
    if state is None:
        return Refusal(REFUSED, f"{surface.words(deck)} has no media channels")
    gone = state.missing_by_channel()
    spec = getattr(getattr(getattr(deck, "loaded_patch", None), "graph", None), "spec", None)
    keys = getattr(spec, "keys", ())
    out = {}
    for c, ch in state.channels.items():
        head = state.playhead(c)
        node = channel_name(c)
        out[c] = {"bin": list(ch.bin), "slot": ch.index(), "status": state.status(c),
                  "playhead": None if head is None else [float(head[0]), float(head[1])],
                  "missing": list(gone.get(c, ())), "keyed": node in keys,
                  "node": node, "key": f"{key_state_id(node)}."}
    return {"deck": surface.words(deck), "channels": out}


def sound(surface: Any, by: Any) -> dict[str, Any] | None:
    """The media mixer's line and whether it warns (`Mixer.failed`); None
    until a channel's sound has first been turned on."""
    state = channels_of(surface.deck_of(by))
    m = getattr(state, "mixer", None) if state is not None else None
    if m is None:
        return None
    return {"line": m.line(), "failed": bool(getattr(m, "failed", False))}


def files(surface: Any, by: Any, since: Any = None) -> dict[str, Any] | Refusal:
    """The media folder as a library lists it: whether there is one, whether
    it has a shared half, the scan's key, and (unless the key is `since`)
    its stills and clips as [id, kind, status, mtime]."""
    if (why := _panel_only(by, "the media folder")) is not None:
        return why
    folder = handle(surface, surface.deck_of(by), "folder")
    if folder is None:
        return {"folder": False, "shared": False, "key": None, "entries": None, "local": None}
    entries = getattr(folder, "entries", ())
    key = [id(folder), id(entries), getattr(folder, "changed", 0)]
    local = getattr(folder, "local", None)
    return {"folder": True, "shared": getattr(folder, "shared", None) is not None, "key": key,
            "local": None if local is None else str(local),
            "entries": None if since == key else [[e.sid, e.kind, e.status, e.mtime]
                                                  for e in entries if e.kind in SHOWN]}


def feeds(surface: Any, by: Any) -> dict[str, Any] | Refusal:
    """The live feeds as [id, status], the resolver's built-ins first, then
    what the devices found; and whether this Mac looks for NDI senders."""
    if (why := _panel_only(by, "the live feeds")) is not None:
        return why
    deck = surface.deck_of(by)
    found: dict[str, Any] = {}
    builtin = getattr(getattr(channels_of(deck), "resolver", None), "builtin", None)
    if builtin:
        found.update(builtin)
    devices = handle(surface, deck, "devices")
    fn = getattr(devices, "media_feeds", None)
    if fn is not None:
        try:
            for sid, feed in fn().items():
                found.setdefault(sid, feed)
        except Exception:  # noqa: BLE001, S110 — a device's listing must not fail the read
            pass
    return {"feeds": [[sid, str(getattr(feed, "status", "") or "")] for sid, feed in found.items()],
            "ndi": _listening(devices)}


def _listening(devices: Any) -> bool:
    """Is the app's own NDI receiver listed and on here?"""
    get = getattr(devices, "get", None)
    d = get(NDI_ROLE) if get is not None else None
    entry = getattr(d, "entry", None) or {}
    return d is not None and entry.get("enabled", True) is not False


def outputs(surface: Any, by: Any) -> list[dict[str, Any]] | Refusal:
    """Each output this Mac may send over NDI: its number, the name it sends
    under ("" for none), its NDI publisher's line (None before it starts)
    and the name it would send under."""
    if (why := _panel_only(by, "the outputs")) is not None:
        return why
    out = []
    for sl in handle(surface, surface.deck_of(by), "outputs") or ():
        if not publish.can_ask(sl):
            continue
        pub = next((p for p in getattr(sl, "publishers", None) or () if p.kind == "ndi"), None)
        out.append({"n": sl.n, "name": publish.ndi_of(sl),
                    "line": None if pub is None else publish.line(pub),
                    "default": publish.default_ndi_name(sl.n)})
    return out


def recorder(surface: Any, by: Any) -> dict[str, Any] | None | Refusal:
    """The recorder as the panel shows it; None with no recorder or no
    ``record.on`` on the deck. ``recording`` is what was asked, ``on`` what
    runs; ``elapsed`` (s, ``time`` its ``mm:ss``), ``fps`` (what the file
    gets) and ``dropped`` are the running recording's, 0 while idle."""
    if (why := _panel_only(by, "the recorder")) is not None:
        return why
    deck = surface.deck_of(by)
    rec = handle(surface, deck, "recorder")
    reg = getattr(deck, "reg", None)
    if rec is None or reg is None or record.RECORD_ON not in reg:
        return None
    p = rec.preset
    choices = record.audio_choices(handle(surface, deck, "audio"))
    size = rec.src_size or getattr(getattr(getattr(deck, "renderer", None), "scene", None),
                                   "size", None)
    return {"recording": bool(rec.recording), "on": bool(rec.on), "folder": str(rec.folder or rec.work),
            "preset": {"key": p.key, "label": p.label, "size": list(p.size), "fps": p.fps},
            "presets": [{"key": q.key, "label": q.label, "size": list(q.size), "fps": q.fps}
                        for q in record.PRESETS],
            "audio": rec.audio,
            "audio_label": dict(choices).get(rec.audio)
            or f"{record.choice_label(rec.audio)} (not here)",
            "audio_choices": [[k, t] for k, t in choices],
            "line": rec.line(), "crop": rec.note(tuple(size)) if size else "",
            "elapsed": float(rec.elapsed()), "time": record.stamp(rec.elapsed()),
            "fps": float(rec.fps), "dropped": int(rec.dropped)}


def take_copy(surface: Any, by: Any) -> dict[str, Any] | None:
    """`by`'s copy to the shared folder: None for none; ``running`` while it
    runs; once done, its new id (``to``) or what failed (``error``), then
    forgotten."""
    held = surface.__dict__.setdefault("media_copies", {})
    got = held.get(by.id)
    if got is None:
        return None
    sid, fut = got
    if not fut.done():
        return {"id": sid, "running": True}
    del held[by.id]
    try:
        return {"id": sid, "to": fut.result()}
    except Exception as e:  # noqa: BLE001 — a failed copy is said, never raised
        return {"id": sid, "error": str(e)}


# ---- the verbs ----

def check(surface: Any, c: Any, deck: Any, cmd: Any) -> Landing | Refusal:
    """Media verb `cmd` checked on `deck`: its landing, or why not."""
    verb, args = cmd.verb, cmd.args
    if verb in BIN_VERBS:
        return _bin(surface, deck, cmd)
    if verb in ("file_add", "copy_shared"):
        folder = handle(surface, deck, "folder")
        if folder is None:
            return Refusal(REFUSED, "no media folder")
        if verb == "file_add":
            return lambda: {"verb": verb, "id": cmd.id, "source": folder.add_file(cmd.id)}
        if getattr(folder, "shared", None) is None:
            return Refusal(REFUSED, NO_SHARED)
        if not cmd.id.startswith(("local:", "file:")):
            return Refusal(REFUSED, f"{cmd.id} is not a file only this Mac has")
        if hasattr(folder, "path") and folder.path(cmd.id) is None:
            return Refusal(NOTHING, f"{cmd.id} is not on this Mac")
        held = surface.__dict__.setdefault("media_copies", {})
        if c.id in held and not held[c.id][1].done():
            return Refusal(REFUSED, f"a copy of {held[c.id][0]} is still running")
        return _copy(folder, held, c.id, cmd.id)
    on = args.get("on")
    if verb in ("find_ndi", "send_ndi", "send_syphon") and not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"{verb} takes on as true or false, not {on!r}")
    if verb == "find_ndi":
        return _find_ndi(handle(surface, deck, "devices"), bool(on))
    if verb in ("send_ndi", "send_syphon"):
        slots = list(handle(surface, deck, "outputs") or ())
        slot = next((sl for sl in slots if str(sl.n) == cmd.id), None)
        if slot is None:
            return Refusal(NOTHING, f"no output {cmd.id}")
        kind = "NDI" if verb == "send_ndi" else "Syphon"
        if not publish.can_ask(slot):
            return Refusal(REFUSED, f"output {cmd.id} has no window: its {kind} is the config's")
        home = handle(surface, deck, "home")
        if verb == "send_syphon":
            if on and (why := publish.syphon_missing()):
                return Refusal(REFUSED, why)
            return lambda: {"verb": verb, "id": cmd.id,
                            "name": publish.ask_syphon(slot, bool(on), home, slots)}

        def send() -> dict[str, Any]:
            name = publish.ask_ndi(slot, bool(on), home, slots)
            return {"verb": verb, "id": cmd.id, "name": name}
        return send
    return _record_as(handle(surface, deck, "recorder"), args)


def _bin(surface: Any, deck: Any, cmd: Any) -> Landing | Refusal:
    state = channels_of(deck)
    c, args = cmd.id, cmd.args
    if state is None or c not in state.channels:
        return Refusal(NOTHING, f"{surface.words(deck)} has no channel {c!r}")
    stack = getattr(deck, "undo", None) or undo.watching(deck.reg)
    if stack is not None and stack.keeping:
        return Refusal(BUSY, f"a change is held on {surface.words(deck)} (a drag, a ramp, a "
                             "chase); a bin edit waits until it is let go")
    at = args["at"]
    if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at < BIN:
        return Refusal(BAD_VALUE, f"a bin's cell is a whole number 0 to {BIN - 1}, not {at!r}")
    if cmd.verb == "bin_remove":
        def empty() -> dict[str, Any]:
            state.assign(c, at, None)
            return {"verb": cmd.verb, "id": c, "at": at}
        return empty
    if "file" in args:
        folder = handle(surface, deck, "folder")
        if folder is None:
            return Refusal(REFUSED, "no media folder")
        path = args["file"]

        def put_file() -> dict[str, Any]:
            sid = folder.add_file(path)
            state.assign(c, at, sid)
            return {"verb": cmd.verb, "id": c, "at": at, "source": state.channels[c].bin[at]}
        return put_file
    sid = args["source"]
    try:
        ids.parse(sid)
    except ValueError as e:
        return Refusal(BAD_VALUE, str(e))

    def put() -> dict[str, Any]:
        state.assign(c, at, sid)
        return {"verb": cmd.verb, "id": c, "at": at, "source": state.channels[c].bin[at]}
    return put


def _copy(folder: Any, held: dict, cid: str, sid: str) -> Landing:
    def land() -> dict[str, Any]:
        held[cid] = (sid, folder.copy_to_shared(sid))
        return {"verb": "copy_shared", "id": sid, "copying": True}
    return land


def _find_ndi(devices: Any, on: bool) -> Landing | Refusal:
    home = getattr(getattr(devices, "ctx", None), "home", None)
    if devices is None or home is None:
        return Refusal(REFUSED, "no device settings on this Mac")

    def land() -> dict[str, Any]:
        devicesettings.keep(home, NDI_ROLE, {"enabled": on})
        devices.relist()
        return {"verb": "find_ndi", "on": on,
                "said": ("looking for NDI senders — they list here as ndi:<name>" if on
                         else "stopped looking for NDI senders")}
    return land


def _record_as(rec: Any, args: Any) -> Landing | Refusal:
    if rec is None:
        return Refusal(REFUSED, "no recorder")
    preset, audio = args.get("preset"), args.get("audio")
    if preset is None and audio is None:
        return Refusal(BAD_VALUE, "record_as names a format, a sound or both")
    keys = [p.key for p in record.PRESETS]
    if preset is not None and preset not in keys:
        return Refusal(BAD_VALUE, f"a recording's format is {', '.join(keys)}, not {preset!r}")
    if audio is not None and not isinstance(audio, str):
        return Refusal(BAD_VALUE, f"a recording's sound is words, not {audio!r}")

    def land() -> dict[str, Any]:
        rec.choose(preset=preset, audio=audio)
        return {"verb": "record_as", "preset": rec.preset.key, "audio": rec.audio}
    return land


# ---- pictures by name: a channel's picture, a source's thumbnail ----

def _uv(flipped: bool) -> tuple[tuple[int, int], tuple[int, int]]:
    """A texture's corners: rows top first (an upload), else GL's."""
    return ((0, 0), (1, 1)) if flipped else ((0, 1), (1, 0))


def _texture(tex: Any, flipped: bool) -> dict[str, Any]:
    uv0, uv1 = _uv(flipped)
    return {"glo": int(tex.glo), "size": [int(tex.size[0]), int(tex.size[1])],
            "uv0": uv0, "uv1": uv1}


def _thumb_key(folder: Any, sid: str) -> tuple[str, float]:
    e = folder.entry(sid) if hasattr(folder, "entry") else None
    return (sid, float(getattr(e, "mtime", 0.0) or 0.0))


def channel_picture(surface: Any, by: Any, c: str) -> dict[str, Any] | None:
    """Channel `c`'s picture as its deck's renderer read it this frame."""
    r = getattr(surface.deck_of(by), "renderer", None)
    shown = r.media_shown(c) if r is not None and hasattr(r, "media_shown") else None
    if shown is None:
        return None
    tex, flipped = shown
    return _texture(tex, flipped)


def ask_channels(surface: Any, by: Any, cs: Iterable[str]) -> None:
    """The renderer reads these channels this frame, besides those asked
    for already (it lets them go at its frame's end)."""
    r = getattr(surface.deck_of(by), "renderer", None)
    if r is not None and hasattr(r, "media_watch"):
        r.media_watch = set(r.media_watch or ()) | set(cs)


def thumb_picture(surface: Any, by: Any, sid: str) -> dict[str, Any] | None:
    """Source `sid`'s thumbnail once the renderer has it."""
    deck = surface.deck_of(by)
    r, folder = getattr(deck, "renderer", None), handle(surface, deck, "folder")
    if r is None or folder is None or not hasattr(r, "ui_texture"):
        return None
    tex = r.ui_texture(_thumb_key(folder, sid))
    return None if tex is None else _texture(tex, True)


def thumb_texture(surface: Any, by: Any, sid: str) -> tuple[Any, Any, Any] | None:
    """Source `sid`'s thumbnail as `thumb_picture` finds it: (its texture,
    the corners of its picture, ``uv0`` and ``uv1``); None until the
    renderer has it."""
    deck = surface.deck_of(by)
    r, folder = getattr(deck, "renderer", None), handle(surface, deck, "folder")
    if r is None or folder is None or not hasattr(r, "ui_texture"):
        return None
    tex = r.ui_texture(_thumb_key(folder, sid))
    return None if tex is None else (tex, *_uv(True))


def thumbs(surface: Any) -> dict[str, Any]:
    """The thumbnails' state on the surface: decoded or decoding, least
    recently asked first, and the decodes running now by key (one let go
    from the first is counted here until it ends)."""
    return surface.__dict__.setdefault("media_thumbs", {"thumbs": {}, "decoding": {}})


def ask_thumbs(surface: Any, by: Any, sids: Iterable[str]) -> None:
    """The thumbnails of `sids`, which the client shows: each the renderer
    lacks asked of the folder, decoded on the pool, handed to the renderer."""
    deck = surface.deck_of(by)
    r, folder = getattr(deck, "renderer", None), handle(surface, deck, "folder")
    if r is None or folder is None or not hasattr(r, "ui_texture"):
        return
    st = thumbs(surface)
    handed = 0
    for sid in sids:
        key = _thumb_key(folder, sid)
        if r.ui_texture(key) is None:
            handed += _want(st, folder, r, sid, key, handed < UPLOADS)


def _want(st: dict, folder: Any, r: Any, sid: str, key: Any, may_hand: bool) -> int:
    """One thumbnail: asked of the folder (which makes it on the pool), decoded
    on the pool once, then handed to the renderer, again whenever the renderer
    has let it go. One that would not decode is remembered (False) and not
    tried again while it is kept. How many it handed over (0 or 1)."""
    kept = st["thumbs"]
    got = kept.pop(key, None)
    if got is not None:
        kept[key] = got                       # asked now: the newest
    else:
        busy = st["decoding"]
        for k in [k for k, f in busy.items() if f.done()]:
            del busy[k]
        if len(busy) >= DECODES:
            return 0
        path = folder.thumb(sid)
        if path is None:
            return 0
        try:
            kept[key] = busy[key] = pool.submit(decode, path)
        except RuntimeError:            # the pool is shutting down (app exit)
            return 0
        while len(kept) > THUMBS_KEPT:
            gone = kept.pop(next(iter(kept)))
            if isinstance(gone, Future):
                gone.cancel()            # not started yet: never decoded
        return 0
    if isinstance(got, Future):
        if not got.done():
            return 0
        try:
            got = kept[key] = got.result()
        except Exception:  # noqa: BLE001 — a bad thumbnail just stays a dark box
            kept[key] = False
            return 0
    if got and may_hand:
        size, data = got
        r.ui_upload(key, size, data)
        return 1
    return 0


def decode(path: Any) -> tuple[tuple[int, int], bytes]:
    """A thumbnail PNG as RGBA8 rows, top first — on the media pool."""
    from PIL import Image

    with Image.open(path) as im:
        rgba = im.convert("RGBA")
        return rgba.size, rgba.tobytes()


def wait_thumbs(surface: Any, timeout: float = 5.0) -> None:
    """Every thumbnail decode under way finished (tests and tools)."""
    for f in list(thumbs(surface)["thumbs"].values()):
        if isinstance(f, Future):
            try:
                f.result(timeout=timeout)
            except Exception:  # noqa: BLE001, S110 — `_want` remembers what failed
                pass
