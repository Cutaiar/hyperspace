"""A command the engine did not take: a short stable code and the engine's
words.

`code` is what a client branches on; `words` are what a person or a language
model reads, the engine's own sentence, never rewritten by a client. `at` is
the index of the command in its batch that was refused (None: the batch as a
whole). A refusal is data: it is returned, never raised.

A leaf: imports nothing from the package."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# the codes, stable: a client's grammar branches on them
NO_PARAM = "no-param"          # the id names no param on the client's deck
KIND = "kind"                  # the verb or the value's form does not fit the param's kind
BAD_VALUE = "bad-value"        # a number that is not one, or out of the form's range
NO_CHOICE = "no-choice"        # an enum's choice by a name it does not have
MOVED = "moved"                # compare-and-set: the base moved since the client read it
STALE_EPOCH = "stale-epoch"    # the graph landed since the client read its ids
META = "meta"                  # the meta controller's param, outside the client's role
OUTSIDE = "outside"            # a param in no part of a patch, outside the client's role
COST = "cost"                  # a knob that can cost a frame, outside the client's role
ALIAS = "alias"                # a view onto another param, never written itself
ROLE = "role"                  # a verb the client's role may not use
BAD_COMMAND = "bad-command"    # a command or a batch the protocol cannot read
NO_CLIENT = "no-client"        # a client id that said no hello, or not the session's own
FAILED = "failed"              # a write raised after the batch was checked
BUSY = "busy"                  # a client's queue is full: it sends faster than the frame lands
NOT_YOURS = "not-yours"        # an undo or redo of a step another client made
NOTHING = "nothing"            # nothing to undo or redo on the stack
NO_NODE = "no-node"            # a graph verb's node or port is not in the graph
NO_GESTURE = "no-gesture"      # a perform or an end of a gesture that was not begun
NO_QUESTION = "no-question"    # an answer to a question that is not open
ANSWERED = "answered"          # an answer to a question another client answered first
WOULD_ASK = "would-ask"        # a command that would ask a question, from a client refused rather than asked
WRONG_PROTOCOL = "protocol"    # a hello in a protocol or version this engine does not speak
BAD_TOKEN = "token"            # a hello whose token is not the engine's
HELD = "held"                  # a hello that waits, while a live session has its instance
REFUSED = "refused"            # an engine refusal with no code of its own (a graph verb's words)
NO_CLOCK = "no-clock"          # the deck has no clock (a Link asked of a deck without one)
NO_LEARN = "no-learn"          # the deck has no learn, or no desk control is picked to map
NO_PLAYERS = "no-players"      # a player verb on an engine with no meta controller
NO_DEVICES = "no-devices"      # no device registry, or a controller neither it nor the players name
UNFIT = "unfit"                # a read whose answer JSON has no form for: it cannot cross the wire

CODES = (NO_PARAM, KIND, BAD_VALUE, NO_CHOICE, MOVED, STALE_EPOCH, META, OUTSIDE, COST, ALIAS, ROLE,
         BAD_COMMAND, NO_CLIENT, FAILED, BUSY, NOT_YOURS, NOTHING, NO_NODE, NO_GESTURE, NO_LEARN,
         NO_QUESTION, ANSWERED, WOULD_ASK, WRONG_PROTOCOL, BAD_TOKEN, HELD, REFUSED, NO_PLAYERS,
         NO_DEVICES, NO_CLOCK, UNFIT)

# a read a panel's mirror has asked and not yet heard (`wire.remote`): the
# panel's own word for "nothing to draw yet", never an engine's refusal
NOT_YET = "not-yet"
NOT_YET_WORDS = "the engine has not answered this read yet"

STALE_WORDS = "the graph changed since you read it; read again"


@dataclass(frozen=True)
class Refusal:
    """`code` one of `CODES`; `words` the engine's sentence; `at` the command's index."""

    code: str
    words: str
    at: int | None = None

    def placed(self, at: int) -> Refusal:
        """The same refusal, pinned to command `at` of its batch."""
        return Refusal(self.code, self.words, at)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"code": self.code, "words": self.words}
        if self.at is not None:
            out["at"] = self.at
        return out

    @classmethod
    def from_json(cls, doc: dict[str, Any]) -> Refusal:
        """A refusal as the engine wrote it (`to_json`); a doc with no code or
        words raises KeyError."""
        at = doc.get("at")
        return cls(str(doc["code"]), str(doc["words"]),
                   at if isinstance(at, int) and not isinstance(at, bool) else None)
