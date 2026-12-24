"""A panel's keys as the engine reads them: what a panel window in another
process sends once a panel frame (the ``keys`` message), and the state the
engine keeps of it per panel session (`PanelKeys`), which the host's key
source (`app.Keys`) reads ahead of the frame's key rows.

A message is one JSON object:

    {"down": [key, ...],             the keys down in the panel window now
     "pressed": [[key, mods], ...],  the keys that went down since its last message, in order,
                                     each with the modifiers held at the press
     "typing": bool,                 the panel's text field or menu search has the keyboard
     "menu": bool,                   a menu's search field or the command palette has it
     "where": false | true | "<stack>" | null,   what ⌘Z goes by (`undo.where`)
     "chords": [[name, [modifier, ...]], ...]}   the panel's own key rows (`ui_nav.key_chords`);
                                                 left out: as the last message said (a panel
                                                 says them when they change, after a refusal,
                                                 and at least every `CHORDS_S` it sends)

A key is a GLFW key code and `mods` GLFW's modifier bits (`MOD_SHIFT` …); the
modifiers are spelled as a key row spells them (``SHIFT``, ``SUPER``,
``CONTROL``). The panel's own rule for typing travels with the message: a key
counts only where the panel was not typing when it read it, but Tab
(`THROUGH`), which no text field takes, unless a menu has the keyboard
(`free`). So a press is kept or dropped as it arrives, by the flags of the
message that carried it.

**Latest wins for the state, presses accumulate.** Each message replaces
what the session holds down and its flags; its presses are added to those
not yet taken (at most `KEPT`), so a tap shorter than a frame of either side
is still one press, taken once by the next engine frame (`take_presses`).
A press is the only edge a panel makes: a key that is down with no press
(held since before a stall, or a chord the panel claimed for itself) fires
nothing.

**Nothing stays down.** The state is the session's: the session ends, and
what it held goes with it (`ClientsDevice.panel_keys` keeps only live
sessions'). A panel sends at least every `RESEND_S` while a key is down;
a session that has said nothing for `STALE_S` holds nothing down, so a panel
that hangs with a key held lets go of it.

Imports the package's `refusal`; no window library."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .refusal import BAD_VALUE, Refusal

TAB = 258                   # GLFW_KEY_TAB
THROUGH = frozenset((TAB,))     # read while a text field is typed into (`free`)
# the keys whose ⌘ press is a panel's chord (paste, back, forward: `ui_keys.claim`),
# GLFW_KEY_V, GLFW_KEY_LEFT_BRACKET and GLFW_KEY_RIGHT_BRACKET
PANEL_CHORDS = (86, 91, 93)
KEY_LO, KEY_HI = 32, 348    # GLFW's key codes, GLFW_KEY_SPACE to GLFW_KEY_LAST
MOD_SHIFT, MOD_CONTROL, MOD_ALT, MOD_SUPER = 1, 2, 4, 8
MODS = {"SHIFT": MOD_SHIFT, "CONTROL": MOD_CONTROL, "SUPER": MOD_SUPER}
MODIFIER_KEYS = {           # each modifier's two keys, left and right
    MOD_SHIFT: (340, 344), MOD_CONTROL: (341, 345), MOD_ALT: (342, 346), MOD_SUPER: (343, 347)}
MAX_DOWN = 32               # keys a message may say are down
MAX_PRESSED = 64            # presses one message may carry
MAX_CHORDS = 256            # chords one message may carry
KEPT = 64                   # presses a session keeps untaken; older ones go first
STALE_S = 0.5               # silence after which a session holds nothing down
RESEND_S = 0.1              # a panel's longest silence while a key is down
CHORDS_S = 1.0              # a panel's longest wait to say its rows again, in a message it sends

WORDS = "keys takes {what}, not {got!r}"


def free(key: int, typing: bool, menu: bool) -> bool:
    """Does `key` count from a panel that is `typing` (in a `menu`)?"""
    return not typing or (key in THROUGH and not menu)


def _key(x: Any) -> bool:
    return isinstance(x, int) and not isinstance(x, bool) and KEY_LO <= x <= KEY_HI


def read(doc: Any) -> dict[str, Any] | Refusal:
    """A ``keys`` message checked: its fields as `PanelKeys.take` reads them,
    or why not (a refusal in words, nothing kept)."""
    if not isinstance(doc, dict):
        return Refusal(BAD_VALUE, WORDS.format(what="one object", got=doc))
    down = doc.get("down", [])
    if not isinstance(down, list) or len(down) > MAX_DOWN or not all(_key(k) for k in down):
        return Refusal(BAD_VALUE, WORDS.format(what=f"down as at most {MAX_DOWN} key codes", got=down))
    pressed = doc.get("pressed", [])
    if (not isinstance(pressed, list) or len(pressed) > MAX_PRESSED
            or not all(isinstance(p, list) and len(p) == 2 and _key(p[0])
                       and isinstance(p[1], int) and not isinstance(p[1], bool) and 0 <= p[1] < 256
                       for p in pressed)):
        return Refusal(BAD_VALUE, WORDS.format(
            what=f"pressed as at most {MAX_PRESSED} [key, mods] pairs", got=pressed))
    flags = {}
    for name in ("typing", "menu"):
        got = doc.get(name, False)
        if not isinstance(got, bool):
            return Refusal(BAD_VALUE, WORDS.format(what=f"{name} as true or false", got=got))
        flags[name] = got
    where = doc.get("where", False)
    if where is not None and not isinstance(where, (bool, str)):
        return Refusal(BAD_VALUE, WORDS.format(what="where as true, false, a stack's name or null",
                                               got=where))
    out: dict[str, Any] = {"down": frozenset(down), "pressed": [(k, m) for k, m in pressed],
                           "where": where, **flags}
    if "chords" in doc:
        chords = doc["chords"]
        if (not isinstance(chords, list) or len(chords) > MAX_CHORDS
                or not all(isinstance(c, list) and len(c) == 2 and isinstance(c[0], str)
                           and isinstance(c[1], list) and all(m in MODS for m in c[1])
                           for c in chords)):
            return Refusal(BAD_VALUE, WORDS.format(
                what=f"chords as at most {MAX_CHORDS} [name, [modifier, ...]] pairs", got=chords))
        out["chords"] = [(n, frozenset(m)) for n, m in chords]
    return out


class PanelKeys:
    """One panel session's keys, as its messages left them (see the module).
    `at` is when the last message came, on the clock the caller reads."""

    def __init__(self) -> None:
        self.down: frozenset[int] = frozenset()     # down in the panel window
        self.free: frozenset[int] = frozenset()     # …of those, the ones that count
        self.presses: list[tuple[int, int]] = []    # (key, mods), not yet taken
        self.typing = self.menu = False
        self.where: bool | str | None = False
        self.chords: list[tuple[str, frozenset[str]]] = []
        self.at = 0.0

    def take(self, got: dict[str, Any], now: float) -> None:
        """Message `got` (`read`'s) as it arrived at `now`."""
        typing, menu = got["typing"], got["menu"]
        self.typing, self.menu, self.where = typing, menu, got["where"]
        self.down = got["down"]
        self.free = frozenset(k for k in self.down if free(k, typing, menu))
        self.presses += [(k, m) for k, m in got["pressed"] if free(k, typing, menu)]
        del self.presses[:-KEPT]
        if "chords" in got:
            self.chords = got["chords"]
        self.at = now

    def held(self, now: float) -> tuple[frozenset[int], frozenset[int]]:
        """(what counts as down, what is down at all) at `now`: nothing once
        the session has been silent `STALE_S`."""
        if now - self.at >= STALE_S:
            return frozenset(), frozenset()
        return self.free, self.down

    def take_presses(self) -> list[tuple[int, int]]:
        """The presses since the last take, oldest first; taken."""
        got, self.presses = self.presses, []
        return got


def mods_of(keys: Iterable[int]) -> int:
    """The modifier bits the keys `keys` hold down."""
    out = 0
    for bit, pair in MODIFIER_KEYS.items():
        if any(k in pair for k in keys):
            out |= bit
    return out
