"""The protocol's messages a client sends and the engine answers: a command,
a batch of them, and the reply.

A **command** is a verb, the id it acts on and its arguments. A **batch** is
the commands a client sends together: the engine lands it whole, as one undo
step named by `label`, or refuses it whole, writing nothing. `dry` asks
whether it would land and writes nothing. `epoch` is the graph epoch the
client read its ids under (its deck's graph section's, `GraphSection.epoch`);
a batch read under another is refused, since an id may name another node now.

Each message is JSON as it stands (`to_json`, `from_json`), so a transport
moves it without knowing what it says. `from_json` refuses what it cannot
read in words, never raises.

The verbs and their arguments (`VERBS`):

- ``set``: one of ``norm`` (0–1 along the taper), ``value`` (the param's own
  units, clamped or wrapped and snapped), ``choice`` (an enum's choice by
  name), ``at`` (its place among them, from 0), ``on`` (a toggle) or ``text``
  (a text param's words, the ``panel`` role's alone); ``if``, a norm, is
  compare-and-set: the batch is refused when the base has moved more than a
  detent from it. ``between`` true lands a norm where it is, between detents.
- ``nudge``: ``norm`` or ``value``, added to a continuous param's base
  unsnapped, as the mouse's moves are.
- ``press``: a trigger fired.
- ``touch``: a fader on `id` is at ``norm``, whether or not that writes it;
  the result's ``taken`` true says the param wants no write of it
  (`Param.touched`: a timed fade the hand has not moved yet).
- ``keep_live``: what is live kept in choice ``at`` of `id`, a bank's slot,
  when it is empty (`Param.held`), or with ``over`` whatever is in it
  (`Param.save_into`); the result's ``done`` false says nothing was kept.
- ``ramp``: what ``set`` takes, reached over ``over`` (a number above 0) in
  ``unit``: ``s`` (the default), ``beats`` or ``bars`` on the one clock, which
  follows Rekordbox. The engine glides the base once a frame; a choice or a toggle
  switches at the end. The glide ends early when anyone else writes the
  param, on ``cancel``, or when the param goes. Its batch is one undo step,
  complete when it lands, holding the before and the target: an undo while
  it runs cancels it and puts the before back.
- ``cancel``: the glides on the id end where they are.
- ``undo``, ``redo``: one step on ``stack`` (``deck``, the default: the
  client's deck's; ``meta``: the meta controller's), named by no id. A
  batch of its own.
- ``select``: the client's selection, the node `id` names (no id: none). It
  writes nothing and is no undo step: what node mode and a language client's
  ``selected`` read, and what other clients see of it.
- ``answer``: question `id` (`questions.Question`) answered with ``choice``,
  one of its choices; a spawn's also with ``sides``, its answers per
  conflict and device (`questions.read_sides`). The first answer wins. A
  batch of its own.
- ``arm``: param `id` waits for the next gesture, ``want`` (words) what may
  complete it; ``disarm``, named by no id, lets the armed learn go;
  ``unbind``: what is bound to `id` taken off, its desk rows unless ``desk``
  is false and its routes unless ``routes`` is; ``sink``: `id` sent out on
  ``port``; ``map``: the picked desk control put on `id`; ``pick``, named
  by no id: desk control ``source`` picked, or with none the picked one let
  go (``idle``: after that many seconds with no click); ``complete``, named
  by no id: desk control ``source`` completes the armed learn, on a desk of
  ``profile`` (the APC40's, left out), heard as ``op`` where the desk's profile
  can't say. Learn's verbs (`learns`), each a batch of its own, in the
  ``panel`` role; ``complete`` is a desk's too.
- ``request``: Kinect `id` (a device's role) asked for ``kind`` with
  ``value`` where it takes one; ``place``: its ``near``, ``far``,
  ``centre``, ``step`` or ``mirror`` for this run; ``fit``: its body fit's
  ``weights``, ``iterations``, ``height`` or ``reseed``; ``people``: its
  people tracker's ``most``, ``cut``, ``cut_far`` or ``forget``. A Kinect's verbs
  (`kinects`), each a batch of its own, in the ``panel`` role alone.
- ``move_player``: player `id` (its number) to ``duty``; ``register``: it
  holds ``role``. The players' verbs (`players`), each a batch of its own,
  in the ``panel`` role alone.
- ``display_target``: display `id` shows ``target`` (words: ``""`` for
  nothing, ``control``, ``output.N``); ``display_tick``: its ``tick``
  (``fullscreen``, ``flip_x``, ``flip_y``) set to ``on``. The
  displays' rows' edits (`displays`), each a batch of its own, in the
  ``panel`` role alone.
- ``surface``: display `id`'s surface is ``surface`` (a row as
  `surfaces.row_of` writes it), chosen, or with ``held`` shown while a drag
  holds it; ``surface_editor``: the surface editor ``open`` on display `id`
  or closed, and what its window shows (``testcard``, ``solo``, ``slice``,
  ``marks``). A display's surface (`projection`, which says what each
  does), in the ``panel`` role alone: a ``surface`` is a step on the meta
  controller's stack, a drag of them one step; ``surface_editor`` is none.
- ``light``: the desk LED of the note `id` names (``note:0:59``) at
  ``velocity`` (0–127), where no row of the engine's draws that control: a
  panel's own row on a desk button lights it so. It writes no param and is
  no undo step.
- ``dismiss``, named by no id: the render watch's kept lines on the red
  banner let go (`status.dismiss`), a live render error or stall staying. No
  undo step, in the ``panel`` role alone.
- ``claim``: the desk or pad control `id` names (``note:0:59``,
  ``pad:MENU``) is the client's, doing what ``words`` says ("the panel's:
  shows and hides the panel"); a Learn onto it is refused in those words.
  Empty words let it go, and a client's claims go when it does. It writes no
  param and is no undo step.
- ``rename``: analyzer `id` named ``name``; ``retap``: it listens to
  ``channels``, a list of its interface's channels; ``add_analyzer``: a new
  analyzer on interface `id`, on band patch ``patch`` when given;
  ``band_patch``: band patch ``patch`` opened on analyzer `id`. The meta
  controller's analyzer edits (`analyzers`), each a batch of its own, in the
  ``panel`` role alone.
- ``link``, named by no id: the one clock follows Rekordbox (``on``
  true) or runs free from where it is (``on`` false) (`tempo`). A batch of
  its own, no undo step, in the ``panel`` role alone.
- ``add_band``: a band after analyzer `id`'s last; ``remove_band``: its
  band ``band`` dropped; ``open_band``: its band ``band`` is the open one;
  ``save_band_patch``: its bands saved as band patch ``patch``. An
  analyzer's bands (`analyzers`), each a batch of its own, in the ``panel``
  role alone.
- ``wire``: a picture from ``from`` into the port `id` names; ``unwire``:
  what is wired into port `id` (only from ``from``, given); ``drop``: the node
  `id` deleted, with every wire on it; ``crop``: cloud node `id`'s crop quads
  are ``quads``, a list of `cropquads` tables (empty: no crop); ``picture``:
  picture port `id` shows ``show``, one of its picks by name
  (`outputs.choices`, `graphview.set_picture`); ``cloud_device``: point
  cloud node `id` draws the cloud device ``device`` names (a role; ``""``
  none, `graphview.set_cloud_device`); ``switch_channels``: a new switch over
  the patch's channels into picture port `id`, at the channel that fed it
  (`Edit.switch_channels`), its name the result's ``added``. The edit
  layer's verbs (`graphview.Edit`), each landing the graph section. ``drop`` on a listed
  device's node (``device:<role>``) asks the device removal instead
  (`questions`): the reply names the question, and nothing is removed until
  it is answered.
- ``group``, named by no id: canvas nodes ``nodes`` made one group of the
  loaded patch, folded, named ``name`` (absent: "group <n>"); what a group
  may not hold is left out, said in the result's ``refused``, and the new
  group's id is its ``group``. ``ungroup``: group `id`'s entry taken out,
  every node and cable where it was; ``delete_group``: group `id`'s
  member nodes deleted as ``drop`` deletes one (a chain closed over each),
  the entry with them, one undo step; ``rename_group``: it is named
  ``name``; ``open_group``: it is open (``on`` true) or folded; ``leave``,
  named by no id: each of ``moves`` (``[group, node]``) taken out of its
  group, a group its last member leaves gone with it; ``wire_saved``: each
  of group `id`'s open pins wired as its patch was saved where the port is
  free, the rest said in ``refused``; ``take_over``: the same, cutting what
  feeds a port it needs, refused unless ``cuts`` (``[[from, to], …]``) and
  ``wires`` are what the take-over read (`Surface.take_over`) still says.
  The loaded patch's groups (`graphview.group_verb`), graph verbs: a
  position or a group's area on the canvas is the panel's layout, no verb.
- ``connect``: a cable from pin ``from`` to pin `id` (either order), as a
  drag on GRAPH makes it (`graphview.Edit.connect`): a route, a setter row,
  a macro's subscriber, a modifier's input, a lane's envelope, a cable's
  end moved, or a picture wired; ``named``: an idle macro at ``from`` named
  first (`Edit.show_macro`). ``new`` in place of ``from``: a new voice of
  that bank (``lfo``, ``env``: `Edit.add_voice`) is the cable's source, in
  the same step. Onto a param a performer holds, or from a pair
  whose poles have rows, it asks as ``route`` does (`questions`), a batch
  of its own; the reply names the question. ``disconnect``: cable `id`
  taken out (`Edit.disconnect`); ``insert_modifier``: a modifier of
  ``kind`` (or modifier ``kind`` by its id) into route or input cable `id`
  (`Edit.insert_modifier`); ``put_onto``: picture node ``node`` onto picture
  cable `id`, its picture into ``inlet`` where it has several
  (`Edit.place_node`); ``depth``: field cable `id` into a knob at ``depth``
  (`Edit.set_depth`). The cable verbs (`cables`), each a batch of its own,
  named by the ids of the client's last graph read (`Surface.graph`), in
  the ``panel`` role alone: a picture cable's step carries the graph
  section, as a graph verb's does, and waits while a step is held; a value
  cable's is a step on the deck's stack.
- ``spawn``: the library's patch `id` (its slug) spawned into the loadable
  patch as a group, its layout at ``at`` (``[x, y]``, layout units; none: at
  the canvas's origin), its pins open, or spliced into the picture cable ``into`` (``[from,
  to]``, as the edit layer names its ends). One whose rows collide with the
  loadable patch's, or whose devices the device registry holds set up
  differently, asks instead (`questions`); the reply names the question.
  A graph verb.
- ``save_patch``: group `id` of the loadable patch written as the library's
  patch ``name`` with ``note``, its layout the client's ``layout`` (``{node
  id: [x, y]}``, null where it has none) over the map ``token`` and
  ``serial`` name, written only while the loaded patch's map is still that
  one (neither: the map as the save finds it): the group then names the patch
  (`patching`, which says what it does). A graph verb, the ``panel`` role's
  alone.
- ``keep_layout`` (``token``, ``serial``, ``layout``), named by no id: a
  panel's own positions over one of its deck's layout maps, kept for the
  saves no client asks for (`patching`); no undo step, the ``panel`` role's
  alone.
- ``load`` (``name``), ``step`` (``by``, 1 or −1), ``reset``, ``new`` (``at``,
  where its nodes are laid out), ``save`` and ``save_as`` (``name``): the
  library's verbs on the group `id` names, each a batch of its own; those
  that load take ``air``, and ``load`` takes ``off_air``, the deck off air by
  the meta controller's road (`library`, which says what each does).
  ``save``, ``save_as`` and ``save_new`` take ``layout``, ``token`` and
  ``serial``, the saving client's positions and the map they are over, as
  ``save_patch``'s.
- ``rename_patch`` (``name``, ``to``), ``trash`` (``name``), ``move_patch``
  (``name``, ``folder``) and ``save_new`` (``name``, ``folder``) on the group
  `id` names; ``restore``, the trashed file `id` names; ``empty_trash``,
  named by no id; ``retake`` on the loadable patches, a new thumbnail of the
  client's deck's patch; ``launch_opens`` (``opens``) on the loadable
  patches, what a launch opens on this Mac: the files' own verbs, each a batch of its own and no
  undo step. Library verbs, the ``panel`` role's alone (`library`).
- ``choose``, ``create`` and ``append`` (``name``), ``remove`` (``at``,
  ``name``), ``dwell`` (``at``, ``name``, ``value``) and ``play_at_launch``
  (``on``): the playlist's verbs on the id ``playlist``, each a batch of its
  own and no undo step (`playlists`, which says what each does).
- ``route``: a performer row from ``source`` (or ``lane``, a lane of the
  analyzer the desk controls; neither: its open band) into the param `id`,
  ``op`` (``push``, the default) at ``depth``; ``unroute``: the routes from
  ``source`` into `id` taken out (only those of ``op``, given, and of those
  only the ones ``enabled`` names, given, when more than one is left);
  ``enable``:
  those routes switched ``on`` or off; ``gate``: those routes gated by the
  switch ``when`` names (absent: ungated), ``enable`` and ``unroute`` also
  switching and taking out a sink row (``source`` out to port `id`); ``tune``: the route's ``depth``,
  ``rest``, ``scale``, ``feel`` or ``to_op``; ``move``: the row from
  ``source`` re-pointed at ``to_target``, or its source moved to
  ``to_source``; ``unmap``: the loaded patch's desk row on control
  ``source`` taken out; ``label_macro``: macro `id`'s ``label``;
  ``add_sub``: a subscriber of macro `id` on param ``base`` or on route
  ``route`` (``[source, target]``), from ``lo`` to ``hi`` (a base
  subscriber given neither: from where its param sits to its fader's end;
  else 0 and 1 where not given); ``edit_sub``:
  its subscriber ``at``'s ``base``, ``route``, ``lo``, ``hi`` or ``window``
  (held by its centre and width rather than its ends);
  ``remove_sub``: its subscriber ``at`` taken out; ``add_modifier``: a
  modifier of kind `id` reading ``inputs`` with ``params``;
  ``modifier_input``: modifier `id`'s input ``at`` reading ``source``
  (absent: none); ``remove_modifier``: modifier `id` taken out, the chain
  closed over it; ``listen``: param `id` tagged to listen ``to`` a kind of
  source at ``depth``; ``drive``: param `id` following ``to`` or ``source`` in
  place of what moves it, asking nothing; ``unlisten``: its tag taken off; ``pin``: what its tag
  matched made a route; ``rematch``: the named inputs filled again, no undo
  step; ``point_input``: named input `id` reading ``source`` (absent: it fills
  itself), a step on the meta controller's stack (`listens`). The table's verbs (`rows`), landed
  through the binding table's own doors, in the ``panel`` role alone. A
  ``route``, ``enable`` or ``move`` onto a param a performer holds, or from
  a pair of controls whose poles have rows, asks instead (`questions`), a
  batch of its own; the reply names the question.
- ``bin_add`` (``at``, and ``source`` or ``file``) and ``bin_remove``
  (``at``): channel `id`'s bin cell filled or emptied, a batch with other bin
  verbs and ``set``s, one undo step; ``file_add``: the file at path `id` on
  the media folder's books; ``copy_shared``: file `id` copied into the
  shared folder; ``find_ndi`` (``on``), named by no id: this Mac looks for
  NDI senders; ``send_ndi`` (``on``): output `id` sends over NDI;
  ``send_syphon`` (``on``): output `id` publishes as a Syphon server;
  ``record_as`` (``preset``, ``audio``), named by no id: the next
  recording's. ``computers`` (``do``: ``pair`` shows a code for another computer,
  ``stop`` takes it back, ``forget`` lets the one with ``key`` in no more: `computers`).
  The media verbs (`media`, which says what each does), the
  ``panel`` role's alone.
- ``add_voice``: an extra envelope in the bank `id` names (``env``);
  ``remove_voice``: the extra envelope `id` names (``env.7``). The envelope
  bank's verbs (`seq`), each a batch of its own, in the ``panel`` role alone.
- ``play_file`` (``file``), named by no id: the audio engine plays that file
  as its source. A batch of its own and no undo step, in the ``panel`` role
  alone (`source`).
- ``hands``: the hands tracker `id` (its device's role) told to ``do`` one
  of `hands.DOES`, ``axis`` the axis a solo sends (absent: every axis) and
  ``seconds`` how long a sweep runs. A batch of its own, in the ``panel``
  role alone (`hands`).
- ``crossfade``, named by no id: the fader runs to the deck off air;
  ``copy_on_air``, named by no id: the deck on air's look onto the deck
  off air, one step on that deck's stack; ``point``: the client's own deck
  pointer to deck `id` (``1`` or ``2``). The decks' verbs (`onair`), each a
  batch of its own, in the ``panel`` role alone.
- ``enter_node_mode`` (``role``): that controller onto node `id` of the
  deck's patch; ``leave_node_mode``: controller `id` off its node. Node
  mode's verbs (`nodemodes`), each a batch of its own and one step on the
  deck's stack, in the ``panel`` role alone.
- ``patch_out``, named by no id: the client's deck's loaded patch as one
  blob, its file's text and schema, in the reply's result; ``patch_in``
  (``patch``, that text; ``air``): it loaded on the client's deck, off air
  unless it says ``air``, one undo step. The blob verbs (`blob`, which says
  what each does), each a batch of its own, in the ``panel`` and ``plugin``
  roles.

- ``actions``, named by no id: the log of what the person does at the panel
  (`actions`), ``do`` one of ``start``, ``mark`` (a stretch ends here),
  ``stop`` and ``read`` (why the last one failed has been read). A batch of its own and no undo step, in the ``panel`` role alone.

A **gesture** is a batch's `gesture` id and `phase`: ``begin`` opens one
undo step the gesture holds, ``perform`` lands under it (a client's newer
perform of the same gesture takes the place of one still waiting:
latest-wins), ``end`` lands and closes it: an end may hold no command, and
an end refused still closes it. So a drag at any rate is one step and one
write a frame. A graph verb is a batch of its own, in no gesture.

A leaf but for `refusal`."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from .refusal import BAD_COMMAND, Refusal

PROTOCOL = "hyperspace.control/1"

# verb → the arguments it takes, exactly one of the first group when there is one
VERBS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "set": (("norm", "value", "choice", "at", "on", "text"), ("if", "between")),
    "nudge": (("norm", "value"), ()),
    "press": ((), ()),
    "touch": (("norm",), ()),
    "keep_live": (("at",), ("over",)),
    "ramp": (("norm", "value", "choice", "on"), ("if", "over", "unit")),
    "cancel": ((), ()),
    "undo": ((), ("stack",)),
    "redo": ((), ("stack",)),
    "wire": ((), ("from",)),
    "unwire": ((), ("from",)),
    "drop": ((), ()),
    "spawn": ((), ("at", "into")),
    "add_node": ((), ("of", "at", "into", "inlet")),
    "set_node": (("draw", "blend", "device", "key"), ()),
    "save_patch": ((), ("name", "note", "layout", "token", "serial")),
    "keep_layout": ((), ("token", "serial", "layout")),
    "select": ((), ()),
    "answer": ((), ("choice", "sides")),
    "load": ((), ("name", "air", "off_air")),
    "step": ((), ("by", "air")),
    "reset": ((), ("air",)),
    "new": ((), ("at", "air")),
    "save": ((), ("layout", "token", "serial")),
    "save_as": ((), ("name", "layout", "token", "serial")),
    "rename_patch": ((), ("name", "to")),
    "trash": ((), ("name",)),
    "restore": ((), ()),
    "empty_trash": ((), ()),
    "move_patch": ((), ("name", "folder")),
    "save_new": ((), ("name", "folder", "layout", "token", "serial")),
    "retake": ((), ()),
    "launch_opens": ((), ("opens",)),
    "arm": ((), ("want",)),
    "disarm": ((), ()),
    "unbind": ((), ("desk", "routes")),
    "bind": (("source",), ()),
    "sink": (("port",), ()),
    "map": ((), ()),
    "pick": ((), ("source", "idle")),
    "complete": ((), ("source", "op", "profile", "how", "when", "centred", "depth", "fader")),
    "request": ((), ("kind", "value")),
    "place": ((), ("near", "far", "centre", "step", "mirror")),
    "fit": ((), ("weights", "iterations", "height", "reseed")),
    "people": ((), ("most", "cut", "cut_far", "forget")),
    "crop": ((), ("quads",)),
    "picture": ((), ("show",)),
    "cloud_device": (("device",), ()),
    "switch_channels": ((), ()),
    "move_player": (("duty",), ()),
    "register": (("role",), ()),
    "link": (("on",), ()),
    "light": (("velocity",), ()),
    "dismiss": ((), ()),
    "claim": (("words",), ()),
    "choose": ((), ("name",)),
    "create": ((), ("name",)),
    "append": ((), ("name",)),
    "remove": ((), ("at", "name")),
    "dwell": ((), ("at", "name", "value")),
    "play_at_launch": ((), ("on",)),
    "route": ((), ("source", "lane", "op", "depth")),
    "unroute": ((), ("source", "op", "enabled")),
    "enable": ((), ("source", "op", "on")),
    "move": (("to_source", "to_target"), ("source", "op", "enabled")),
    "tune": ((), ("source", "op", "enabled", "depth", "rest", "scale", "feel", "to_op")),
    "unmap": ((), ("source",)),
    "label_macro": (("label",), ()),
    "add_sub": (("base", "route"), ("lo", "hi")),
    "edit_sub": ((), ("at", "base", "route", "lo", "hi", "window")),
    "remove_sub": ((), ("at",)),
    "listen": ((), ("to", "depth")),
    "drive": (("to", "source"), ()),
    "unlisten": ((), ()),
    "pin": ((), ()),
    "rematch": ((), ()),
    "point_input": ((), ("source",)),
    "add_modifier": ((), ("inputs", "params")),
    "modifier_input": ((), ("at", "source")),
    "remove_modifier": ((), ()),
    "rename": (("name",), ()),
    "retap": (("channels",), ()),
    "add_analyzer": ((), ("patch",)),
    "band_patch": (("patch",), ()),
    "display_target": (("target",), ()),
    "display_tick": ((), ("tick", "on")),
    "surface": (("surface",), ("held",)),
    "surface_editor": ((), ("open", "testcard", "solo", "slice", "marks")),
    "bin_add": (("source", "file"), ("at",)),
    "bin_remove": ((), ("at",)),
    "file_add": ((), ()),
    "copy_shared": ((), ()),
    "find_ndi": (("on",), ()),
    "send_ndi": (("on",), ()),
    "send_syphon": (("on",), ()),
    "record_as": ((), ("preset", "audio")),
    "add_band": ((), ()),
    "remove_band": (("band",), ()),
    "open_band": (("band",), ()),
    "save_band_patch": (("patch",), ()),
    "add_voice": ((), ()),
    "remove_voice": ((), ()),
    "gate": ((), ("source", "op", "when")),
    "hands": ((), ("do", "axis", "seconds")),
    "connect": (("from", "new"), ("named",)),
    "disconnect": ((), ()),
    "insert_modifier": ((), ("kind",)),
    "put_onto": ((), ("node", "inlet")),
    "depth": ((), ("depth",)),
    "play_file": (("file",), ()),
    "group": ((), ("nodes", "name")),
    "ungroup": ((), ()),
    "delete_group": ((), ()),
    "rename_group": (("name",), ()),
    "open_group": (("on",), ()),
    "leave": ((), ("moves",)),
    "wire_saved": ((), ()),
    "take_over": ((), ("cuts", "wires")),
    "crossfade": ((), ()),
    "copy_on_air": ((), ()),
    "point": ((), ()),
    "enter_node_mode": ((), ("role",)),
    "leave_node_mode": ((), ()),
    "patch_out": ((), ()),
    "patch_in": ((), ("patch", "air")),
    "actions": ((), ("do",)),
    "computers": (("do",), ("key",)),
}
# Learn's verbs (`learns`)
LEARN_VERBS = ("arm", "disarm", "unbind", "bind", "sink", "map", "pick", "complete")
# a Kinect's verbs (`kinects`)
KINECT_VERBS = ("request", "place", "fit", "people")
# the players' moves (`players`)
PLAYER_VERBS = ("move_player", "register")
# an analyzer's bands (`analyzers`)
ANALYZER_VERBS = ("add_band", "remove_band", "open_band", "save_band_patch")
# an interface's analyzers, the meta controller's, and an analyzer's bands (`analyzers`)
DEVICE_VERBS = ("rename", "retap", "add_analyzer", "band_patch", *ANALYZER_VERBS)
# the displays' rows (`displays`)
DISPLAY_VERBS = ("display_target", "display_tick")
# a display's surface and its editor (`projection`)
SURFACE_VERBS = ("surface", "surface_editor")
# the verbs that may name no id, and those that are a batch of their own
# the hands tracker's verb (`hands`)
HANDS_VERBS = ("hands",)
# the audio source's verb (`source`)
SOURCE_VERBS = ("play_file",)
# the decks' verbs (`onair`)
DECK_VERBS = ("crossfade", "copy_on_air", "point")
# node mode's verbs (`nodemodes`)
NODE_MODE_VERBS = ("enter_node_mode", "leave_node_mode")
# the loaded patch as one blob, out and in (`blob`)
BLOB_VERBS = ("patch_out", "patch_in")
NO_ID = ("undo", "redo", "select", "disarm", "dismiss", "link", "find_ndi", "record_as",
         "empty_trash", "pick", "complete", "group", "leave", "crossfade", "copy_on_air",
         "keep_layout", "actions", "computers", "rematch",
         *SOURCE_VERBS, *BLOB_VERBS)
ALONE = ("undo", "redo", "answer", "link", *LEARN_VERBS, *KINECT_VERBS, *PLAYER_VERBS,
         *DEVICE_VERBS, *DISPLAY_VERBS,
         "copy_shared", "find_ndi", "send_ndi", "send_syphon", "record_as", *HANDS_VERBS, *SOURCE_VERBS,
         *DECK_VERBS, *NODE_MODE_VERBS, *BLOB_VERBS, "computers")
# a node added, a render node's setting (`nodes`)
NODE_VERBS = ("add_node", "set_node")
# the loaded patch's groups (`graphview.group_verb`)
GROUP_VERBS = ("group", "ungroup", "delete_group", "rename_group", "open_group", "leave", "wire_saved", "take_over")
GRAPH_VERBS = ("wire", "unwire", "drop", "spawn", "save_patch", "crop", "picture", "cloud_device",
               "switch_channels", *NODE_VERBS, *GROUP_VERBS)
# a cable on GRAPH, named by its pins or its id (`cables`)
CABLE_VERBS = ("connect", "disconnect", "insert_modifier", "put_onto", "depth")
# the files' own verbs, no undo step (`library`)
FILE_VERBS = ("rename_patch", "trash", "restore", "empty_trash", "move_patch", "save_new",
              "retake", "launch_opens")
LIBRARY_VERBS = ("load", "step", "reset", "new", "save", "save_as", *FILE_VERBS)
PLAYLIST_VERBS = ("choose", "create", "append", "remove", "dwell", "play_at_launch")
# the listening tags' verbs and the named inputs' (`listens`)
LISTEN_VERBS = ("listen", "drive", "unlisten", "pin", "rematch", "point_input")
TABLE_VERBS = ("route", "unroute", "enable", "gate", "move", "tune", "unmap", "label_macro",
               "add_sub", "edit_sub", "remove_sub", "add_modifier", "modifier_input",
               "remove_modifier", *LISTEN_VERBS)
MODIFIER_VERBS = ("add_modifier", "modifier_input", "remove_modifier")   # named by no param
MEDIA_VERBS = ("bin_add", "bin_remove", "file_add", "copy_shared", "find_ndi", "send_ndi", "send_syphon",
               "record_as")
BANK_VERBS = ("add_voice", "remove_voice")
PHASES = ("begin", "perform", "end")
# verb → the arguments it cannot go without
NEEDS: dict[str, tuple[str, ...]] = {"ramp": ("over",), "wire": ("from",), "answer": ("choice",),
                                     "save_patch": ("name",),
                                     "load": ("name",), "step": ("by",), "save_as": ("name",),
                                     "rename_patch": ("name", "to"), "trash": ("name",),
                                     "move_patch": ("name", "folder"),
                                     "keep_layout": ("token", "serial", "layout"),
                                     "launch_opens": ("opens",),
                                     "choose": ("name",), "create": ("name",), "append": ("name",),
                                     "remove": ("at", "name"), "dwell": ("at", "name", "value"),
                                     "play_at_launch": ("on",),
                                     "request": ("kind",), "crop": ("quads",), "picture": ("show",),
                                     "unroute": ("source",), "enable": ("source", "on"),
                                     "move": ("source",), "tune": ("source",),
                                     "unmap": ("source",), "edit_sub": ("at",),
                                     "remove_sub": ("at",), "modifier_input": ("at",),
                                     "display_tick": ("tick", "on"),
                                     "bin_add": ("at",), "bin_remove": ("at",),
                                     "gate": ("source",), "hands": ("do",),
                                     "complete": ("source",), "group": ("nodes",),
                                     "leave": ("moves",), "take_over": ("cuts", "wires"),
                                     "insert_modifier": ("kind",),
                                     "put_onto": ("node",), "depth": ("depth",),
                                     "enter_node_mode": ("role",), "patch_in": ("patch",),
                                     "actions": ("do",)}
UNITS = ("s", "beats", "bars")


def _bad(words: str) -> Refusal:
    return Refusal(BAD_COMMAND, words)


@dataclass(frozen=True)
class Command:
    """`verb` on `id` with `args`, as `VERBS` lists them."""

    verb: str
    id: str = ""
    args: Mapping[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        return {"verb": self.verb, "id": self.id, **self.args}

    @classmethod
    def from_json(cls, doc: Any) -> Command | Refusal:
        if not isinstance(doc, dict):
            return _bad(f"a command is an object, not {type(doc).__name__}")
        verb = doc.get("verb")
        if not isinstance(verb, str) or verb not in VERBS:
            return _bad(f"no verb {verb!r}: the verbs are {', '.join(VERBS)}")
        pid = doc.get("id", "")
        if not isinstance(pid, str) or (not pid and verb not in NO_ID):
            return _bad(f"{verb} names no id")
        one, also = VERBS[verb]
        args = {k: v for k, v in doc.items() if k not in ("verb", "id")}
        extra = sorted(set(args) - set(one) - set(also))
        if extra:
            return _bad(f"{verb} takes no {', '.join(extra)}")
        given = [k for k in one if k in args]
        if one and len(given) != 1:
            return _bad(f"{verb} {pid} takes exactly one of {', '.join(one)}")
        missing = [k for k in NEEDS.get(verb, ()) if k not in args]
        if missing:
            return _bad(f"{verb} {pid} needs {', '.join(missing)}")
        words = {"answer": ("choice",), "request": ("kind",)}.get(verb, ())
        for k in ("from", "stack", "unit", "name", "to", "want", "port", "duty", "role", "source", "op",
                  "tick", "file", "preset", "when", "do", "show", "to_source", "to_target", "to_op",
                  "kind", "node", "inlet", "new", "of", "draw", "blend", *words):
            if k in args and (not isinstance(args[k], str) or not args[k]):
                return _bad(f"{verb} {pid} takes {k} as words, not {args[k]!r}")
        if "text" in args and not isinstance(args["text"], str):
            return _bad(f"{verb} {pid} takes text as words, not {args['text']!r}")
        for k in ("nodes", "wires"):
            if k in args and (not isinstance(args[k], list)
                              or not all(isinstance(x, str) and x for x in args[k])):
                return _bad(f"{verb} {pid} takes {k} as a list of words, not {args[k]!r}")
        for k in ("moves", "cuts"):
            if k in args and (not isinstance(args[k], list) or not all(
                    isinstance(x, list) and len(x) == 2 and all(isinstance(y, str) and y for y in x)
                    for x in args[k])):
                return _bad(f"{verb} {pid} takes {k} as a list of pairs of words, not {args[k]!r}")
        if verb == "open_group" and not isinstance(args["on"], bool):
            return _bad(f"open_group {pid} takes on as true or false, not {args['on']!r}")
        if verb == "cloud_device" and not isinstance(args["device"], str):
            return _bad(f"cloud_device {pid} takes device as words, not {args['device']!r}")
        if verb == "crop" and not isinstance(args["quads"], list):
            return _bad(f"crop {pid} takes quads as a list of tables, not {args['quads']!r}")
        return cls(verb, pid, args)


@dataclass(frozen=True)
class Batch:
    """A client's commands, landed whole or refused whole (see the module)."""

    client: str
    commands: tuple[Command, ...]
    label: str = ""
    epoch: int | None = None
    dry: bool = False
    gesture: str | None = None
    phase: str = ""

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"client": self.client, "label": self.label,
                               "commands": [c.to_json() for c in self.commands]}
        if self.epoch is not None:
            out["epoch"] = self.epoch
        if self.dry:
            out["dry"] = True
        if self.gesture is not None:
            out["gesture"], out["phase"] = self.gesture, self.phase
        return out

    @classmethod
    def from_json(cls, doc: Any) -> Batch | Refusal:
        if not isinstance(doc, dict):
            return _bad(f"a batch is an object, not {type(doc).__name__}")
        client, label = doc.get("client"), doc.get("label", "")
        if not isinstance(client, str) or not client:
            return _bad("a batch names its client")
        if not isinstance(label, str):
            return _bad("a batch's label is words")
        epoch = doc.get("epoch")
        if epoch is not None and (isinstance(epoch, bool) or not isinstance(epoch, int)):
            return _bad(f"an epoch is a whole number, not {epoch!r}")
        raw = doc.get("commands")
        ends = doc.get("phase") == "end"
        if not isinstance(raw, list) or (not raw and not ends):
            return _bad("a batch holds a list of one command or more (a gesture's end may hold none)")
        dry = doc.get("dry", False)
        if not isinstance(dry, bool):
            return _bad(f"dry is true or false, not {dry!r}")
        gesture, phase = doc.get("gesture"), doc.get("phase", "")
        if gesture is not None and (not isinstance(gesture, str) or not gesture):
            return _bad("a gesture is named by words")
        if (gesture is None) != (phase == "") or (gesture is not None and phase not in PHASES):
            return _bad(f"a gesture has a phase, one of {', '.join(PHASES)}, and a phase a gesture")
        commands = []
        for i, c in enumerate(raw):
            got = Command.from_json(c)
            if isinstance(got, Refusal):
                return got.placed(i)
            commands.append(got)
        return cls(client, tuple(commands), label, epoch, dry, gesture, phase)


@dataclass
class Reply:
    """What the engine says to a batch: `ok` and each command's `results`
    (what it landed on, in the three forms), or the `refusal` and nothing
    written. `deck` names the deck it landed on, as the panel says it;
    `epoch` and `serial` are the engine's after the batch."""

    ok: bool
    refusal: Refusal | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    deck: str = ""
    epoch: int = 0
    serial: int = 0
    dry: bool = False

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"ok": self.ok, "deck": self.deck, "epoch": self.epoch,
                               "serial": self.serial, "results": self.results}
        if self.refusal is not None:
            out["refusal"] = self.refusal.to_json()
        if self.dry:
            out["dry"] = True
        return out

    @classmethod
    def from_json(cls, doc: dict[str, Any]) -> Reply:
        """A reply as the engine wrote it (`to_json`)."""
        r = doc.get("refusal")
        return cls(bool(doc.get("ok")), Refusal.from_json(r) if isinstance(r, dict) else None,
                   list(doc.get("results", [])), str(doc.get("deck", "")), int(doc.get("epoch", 0)),
                   int(doc.get("serial", 0)), bool(doc.get("dry", False)))


def finite(v: Any) -> bool:
    """A number JSON can carry and a param can take: not a bool, not NaN or ±inf."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
