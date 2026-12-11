"""The questions the engine holds, as any client sees and answers them.

A **question** is engine state: something waits on a person's answer, and
nothing has changed yet. Each has an id stable while it is open, the deck it
is on, its words, its choices (with the default and the one that destroys
something), and who asked (a client's id, or None for a person at a desk).
Any client in the ``panel`` role may answer; the first answer wins and a
second is refused, saying the answer given. A question whose cause went (it
was answered on the panel's own modal, or a load replaced what it asked about)
closes with no choice.

Two questions are read off each deck's Learn (`learn.Learn`):

- **Replace / Keep** (``replace``): a learned row asks for a param a
  performer holds (`Learn.pending`); *replace* swaps the performer for it,
  one undo step, *keep* leaves the table as it is (`Learn.resolve_pending`).
- **A pair's overlap** (``pair``): a row on a pair of controls whose poles
  already have rows (`Learn.pair_ask`); *keep both*, *take over* or *cancel*
  (`learn.settle_pair`).

One is asked by a command, and held here until it is answered:

- **The device removal** (``removal``): ``drop`` on an interface or an
  analyzer the shared device list holds (`graphview.device_removal`) names
  the roles that leave the list for every patch and the routes that will
  rest; *remove* takes them out in one edit of the list
  (`graphview.unlist_devices`), no undo step, *cancel* changes nothing. A
  second such ``drop`` while one is open asks again, for both: the open one
  is withdrawn.

A question's `detail` is what a client needs to draw it besides its words
(the removal's roles, each role's name and the resting routes' words).

`Asked.observe` reads each deck's Learn once a frame, in the scene-setter
slot: two attribute reads a deck while nothing asks. Opening and answering
are events (``question``, ``answered``).

Imports `learn`, `undo` and `graphview`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import graphview, undo
from .. import learn as learning

REPLACE, KEEP = "replace", "keep"
REPLACE_CHOICES = (REPLACE, KEEP)
PAIR_CHOICES = (learning.KEEP_BOTH, learning.TAKE_OVER, learning.CANCEL)
REMOVE, CANCEL = "remove", "cancel"
REMOVAL_CHOICES = (REMOVE, CANCEL)
# the kinds read off a deck's Learn each frame; any other is held here until answered
LEARN_KINDS = ("replace", "pair")


@dataclass
class Question:
    """One open (or just closed) question; `cause` is what it waits on."""

    id: str
    kind: str
    deck: Any
    words: list[str]
    choices: tuple[str, ...]
    default: str
    destructive: str | None
    cause: Any = field(repr=False, default=None)
    asker: str | None = None
    answer: str | None = None
    by: str | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_json(self, deck_words: str) -> dict[str, Any]:
        return {"id": self.id, "type": self.kind, "deck": deck_words, "words": self.words,
                "choices": list(self.choices), "default": self.default,
                "destructive": self.destructive, "asker": self.asker, "detail": self.detail}


def _label(reg: Any, pid: str) -> str:
    p = reg.get(pid) if reg is not None else None
    return (getattr(p, "label", "") or pid) if p is not None else pid


def replace_question(qid: str, deck: Any, pending: tuple) -> Question:
    new, old = pending
    router = getattr(deck, "router", None)
    who = router.describe(old) if router is not None else old.describe()
    asks = router.describe(new) if router is not None else new.describe()
    words = [f"{_label(deck.reg, new.target)} is already performed by {who}.", f"{asks} asks for it."]
    return Question(qid, "replace", deck, words, REPLACE_CHOICES, KEEP, REPLACE, pending)


def pair_question(qid: str, deck: Any, ask: Any) -> Question:
    return Question(qid, "pair", deck, learning.pair_lines(ask, deck.reg), PAIR_CHOICES,
                    learning.CANCEL, learning.TAKE_OVER, ask)


def removal_question(qid: str, deck: Any, removal: graphview.Removal, names: dict[str, str],
                     asker: str) -> Question:
    resting = graphview.resting_words(removal.dormant)
    words = [graphview.REMOVE_LOSES, *(names.get(r, r) for r in removal.roles),
             *([resting] if resting else [])]
    return Question(qid, "removal", deck, words, REMOVAL_CHOICES, CANCEL, REMOVE, removal,
                    asker, detail={"roles": list(removal.roles), "names": dict(names),
                                   "dormant": removal.dormant, "resting": resting})


def standing(q: Question) -> bool:
    """Does what `q` asked about still wait: on its deck's Learn, or here?"""
    if q.kind not in LEARN_KINDS:
        return q.cause is not None
    lrn = getattr(q.deck, "learn", None)
    if lrn is None or q.cause is None:
        return False
    return (lrn.pending if q.kind == "replace" else lrn.pair_ask) is q.cause


@dataclass
class Asked:
    """The questions open, by id, and those answered lately (so a second
    answer is told the first)."""

    open: dict[str, Question] = field(default_factory=dict)
    closed: dict[str, Question] = field(default_factory=dict)
    n: int = 0

    def _id(self) -> str:
        self.n += 1
        return f"q{self.n}"

    def observe(self, surface: Any, decks: list[Any]) -> None:
        """Once a frame: a new question each deck's Learn holds opened, one
        whose cause went closed."""
        held = set()
        for deck in decks:
            lrn = getattr(deck, "learn", None)
            if lrn is None:
                continue
            for cause, make in ((getattr(lrn, "pending", None), replace_question),
                                (getattr(lrn, "pair_ask", None), pair_question)):
                if cause is None:
                    continue
                q = next((x for x in self.open.values() if x.cause is cause), None)
                if q is None:
                    q = make(self._id(), deck, cause)
                    self.open[q.id] = q
                    surface.watched.say({"kind": "question", **q.to_json(surface.words(deck))})
                held.add(q.id)
        for qid in [k for k, q in self.open.items() if q.kind in LEARN_KINDS and k not in held]:
            self.close(surface, self.open[qid], None, None)

    def ask(self, surface: Any, make: Any) -> Question:
        """A question a command asks: `make(id)` opened and announced."""
        q = make(self._id())
        self.open[q.id] = q
        surface.watched.say({"kind": "question", **q.to_json(surface.words(q.deck))})
        return q

    def of_kind(self, kind: str) -> Question | None:
        """The open question of `kind` first asked, or None."""
        return next((q for q in self.open.values() if q.kind == kind), None)

    def close(self, surface: Any, q: Question, choice: str | None, by: str | None) -> None:
        self.open.pop(q.id, None)
        q.answer, q.by, q.cause = choice, by, None
        self.closed[q.id] = q
        while len(self.closed) > 64:
            self.closed.pop(next(iter(self.closed)))
        surface.watched.say({"kind": "answered", "id": q.id, "choice": choice, "by": by})

    def settle(self, surface: Any, q: Question, choice: str, by: str, label: str) -> str:
        """Answer `q`, still standing, with `choice` as client `by`: a Learn's
        question by the Learn's own settling, one undo step on the question's
        deck where the table changes (none pushed while a held control keeps a
        step open there: the change lands in it); a removal by one edit of the
        device list. Returns the words said."""
        cause = q.cause
        self.close(surface, q, choice, by)
        if q.kind == "removal":
            if choice != REMOVE:
                return graphview.REMOVE_CANCELLED
            gone = graphview.unlist_devices(surface.devices, cause.roles, surface.control)
            return graphview.REMOVED.format(roles=", ".join(gone) or "nothing")
        lrn = q.deck.learn
        if q.kind == "replace":
            new = cause[0]
            stack = getattr(q.deck, "undo", None) or undo.watching(q.deck.reg)
            if choice == REPLACE and not (stack is not None and stack.keeping):
                undo.push_on(q.deck.reg, f"{label} {new.target}")
            lrn.resolve_pending(choice == REPLACE)
            return f"{choice}: {new.target}"
        lrn.pair_ask = None
        return learning.settle_pair(cause, choice, q.deck.reg)
