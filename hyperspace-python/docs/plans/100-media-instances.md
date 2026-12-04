# Plan 100 — media channels as instanceable nodes

**A design, not a build** (2026-12-04). Asked for, in the owner's words:

> Media needs to get split into instanceable nodes. The patch doesn't need
> to have all media channels immediately visible or on the graph. They
> probably need one media channel to start, and then you should just be able
> to spawn more of them the same way you would spawn any other node.

and, on why:

> The fact that there is a separate media page from the interface that I get
> when I click on a specific media channel is a testament to disjoint,
> non-continuous concepts of what media actually is. This whole idea that
> nodes can exist on the graph and only render a subset of the controls
> they're capable of, and that the main way to edit them is by going to a
> specific page, is totally backwards.

So: a channel is a node the patch owns, made and deleted like any other.
Its selection view is its whole editor. The MEDIA page and GRAPH's
"open on media" chip go away.

The owner answered §12's decisions on 2026-12-04: letters kept, Delete
deletes and says, channels groupable with their bin, the MEDIA page retired
whole.

## 1. What exists today

Every fact below was checked against the code at `46e1b1d`.

- **Eight channels always exist.** `media/channels.py`: `CHANNELS =
  "abcdefgh"`, `BIN = 16`. `Channels.__init__` builds
  `{c: Channel(c) for c in CHANNELS}`, and nothing adds or removes one later.
  `graph.MEDIA_CHANNELS` copies the letters (graph imports no media module),
  and a test holds the two equal.
- **What is per channel.** A `Channel` holds:
  - the bin, 16 source ids;
  - `slot`, `fit`, `rate`, `pos`, `jog`, `loop`, `play_audio`, `gain`;
  - its runtime state: the source, transport, frozen frame and the heard
    soundtrack.
- **Params.** `params.build_patch` declares `media.<c>.{slot, fit, rate, pos,
  jog, loop, audio, gain}` for every channel. They are in group `media`
  (`PATCH_GROUPS`), all persisted. A keyed channel adds
  `key.channel.<c>.*`, declared from the graph's `keys`.
- **The bins are not params.** They are saved in the patch's `media`
  section: `{"channels": {"a": ["shared:…", null, …]}}`, with empty
  channels omitted (`Channels.to_json` / `read_bins`, `loadable.MEDIA_KEY`).
  Undo marks carry them (`library.py` `_bins`).
- **In the graph.**
  - A wire names a channel as `channel.<c>`, and its params come from
    `param_prefix` (`media.<c>`).
  - Any name matching `channel.[a-h]` is a node: no entry declares one.
  - `MediaNode`, `PatternNode` and `Wiring.backdrop` refuse a letter outside
    `MEDIA_CHANNELS`.
- **On the canvas** (`graphview`, `ui_graph`).
  - All eight names are always canvas nodes (`graphview.py:1713`). An unwired
    channel is idle and not drawn.
  - The picker's media ▸ channel a–h reveals one and makes nothing
    (`pick_channel`).
  - Delete cuts a channel's wires, and the channel then goes idle.
  - A channel wears the "outside the patch" lock because
    `patches.FIXTURE_KINDS = ("output", "channel")`. That also keeps channels
    out of groups and saved patches.
  - The starters feed `channel.a`. The switch spawn wires `channel.a…h →
    in1…in8`.
- **The selection view** shows the eight `media.<c>.*` params (owner
  `_media_owner`) under an **open on media** chip (`ui_graph._open_chip`,
  `home_page`). Only the MEDIA page (`ui_media.py`) has:
  - the 16-cell bin;
  - the live picture with its border status and playhead;
  - black is clear;
  - the library: the Shared / This Mac / Live tabs, search, Add file…,
    Copy to shared, Find NDI and Send output N;
  - the missing-sources banner;
  - drop and paste intake.
- **The renderer** reads a channel by its letter (`_media_fit`,
  `media_texture`, `media_now`, `media_shown`). `MediaTextures` keys by
  string and frees only all at once (`release`).
- **Decks.** Each deck has its own `Channels`. `MediaSources` (resolver,
  opener, closer, mixer) is shared (DECISIONS D3, D4). This split stays.
- **The model to copy: backdrops and scenes.**
  - `backdrop.2` is declared by an entry, `{"kind": "backdrop", "instance":
    2}`.
  - `GraphSection._settle` calls `params.declare_backdrops(reg, names)`. That
    adds the params of new instances and removes those of instances no
    longer named, so a picker add, a Delete, an undo and a load all go
    through one road.
  - The first instance keeps its bare id (`params.instance_id`).
- **What names channel letters outside the media code.**
  - Nothing in routing, the desk defaults, the APC40, dream or history (no
    default media bindings, DECISIONS "No desk or APC40 default bindings for
    media").
  - Four shipped loadables name `media.<c>.*` or `channel.<c>`. 33 of 44
    carry a `media` section, mostly empty.
  - 61 test files: 595 matches.

## 2. Ids

**Recommended: keep letters.** A channel is `channel.<letter>`, its params
`media.<letter>.*`. The first is `channel.a`, and a spawn takes the lowest
free letter.

- **Nothing on disk moves.** Every saved wire, value, key, bin, `render:`
  pointable and Learned binding on `media.b.slot` reads as it does today.
- **Letters are already how a performer names channels:** "Channel B", the
  chips and the bin keys.
- **Cost:** a ceiling of 26 channels. A 27th is refused in words
  ("26 channels is the most"). Deleting `b` and spawning again gives `b`
  back, so the ids don't spread.

**The alternative: number them**, as `channel` / `channel.2` with
`media.slot` / `media.2.slot`, like backdrops. That renames every saved
media id, key id and Learned row. It needs a migration of `bindings.json`
as well as the library, and touches most of the 595 test matches. It would
buy consistency with `backdrop.2` and nothing a performer sees.

`MEDIA_CHANNELS` becomes the alphabet a channel letter is drawn from,
`"abcdefghijklmnopqrstuvwxyz"`, still mirrored by `channels.CHANNELS`. Which
letters exist is the patch's: a graph entry per channel (§4).

## 3. What a channel is, per instance

| what | where it lives | edited in |
|---|---|---|
| that it exists | the graph section's entry `{"kind": "channel", "channel": "b"}` | the picker (add), Delete |
| `media.<c>.slot/fit/rate/pos/jog/loop/audio/gain` | patch params, declared by `params.declare_channels(reg, letters)` from `_settle`, removed when the entry goes | the node's selection view |
| its bin (16 ids) | the patch's `media` section, keyed by letter as now | the node's selection view |
| black is clear | the graph's `keys` and `key.channel.<c>.*`, unchanged | the node's selection view, as for any picture node |
| source, transport, sound | `Channels`, made and dropped by `Channels.hold(letters)` | — |

- **`Channels.hold(letters)`** is called from `_settle` on that deck's
  `Channels`, alongside `declare_channels`.
  - It adds a `Channel` for a new letter.
  - It closes a dropped letter's source through `_switch(ch, None)`. The
    closer thread closes the source, and its sound is forgotten, so nothing
    is joined on the frame thread.
  - The mixer stops hearing the dropped channel the next frame, because the
    voices are rebuilt each poll.
- **`MediaTextures.drop(letter)`** frees that letter's slot and preview.
- A deck off air holds its own patch's letters. `MediaSources` is untouched.

## 4. The save format and the old files

**No schema bump, no migration** (changed while building WP A). A channel
exists while any of these is true:

- the graph section has its entry, `{"kind": "channel", "channel": "b"}`;
- a wire comes out of it (as a wire declares `backdrop` or `lookback`);
- the section keys it.

A load also adds an entry for every channel whose bin holds anything. So a
file from before reads as it did: it has the channels it wires or fills. Its
other letters' `media.<c>.*` values are dropped without a note (every file
saved all eight channels' values, so a note would be on every load). The
next save writes an entry for each channel the patch has.

The design above had a bump to `/14` because "no entries" was ambiguous
between an old file and a patch with every channel deleted. Letting wires and
filled bins declare removes the ambiguity: a patch with no entry, no wire
from a channel and no filled bin has no channel, whichever build wrote it.

A build from before refuses a file holding a channel entry in words ("no
node kind"), as it does `backdrop.2`. Both Macs run one build (DECISIONS'
precedent for the backdrops' and scenes' rows).

`hyperspace.patch` files (saved groups) carry a channel and its bin under a
`media` key (WP B). No bump: an older build refuses the key in words.

## 5. A new patch, the picker, Delete

- **A new patch has one channel, `channel.a`.** It is declared, unwired,
  with an empty bin, and drawn where a fresh node is (the session-only
  reveal). `LoadedPatch.new` adds the entry.
- **The picker**: media ▸ **channel** makes the next one. It goes through
  `render_add` → `_new_node` → `_land`, one undo step, like a backdrop. The
  "channel a–h" list goes.
- **Delete removes the channel.** Its wires are cut, the entry, params and
  bin are dropped, and its source is closed. That is one undo step, and undo
  brings back the wiring, the values and the bin (the mark already carries
  the bins).
  - A channel feeding things says what it fed in the status line ("channel
    b deleted: backdrop has no picture"), as a source lifted with ⌘ does
    today.
  - The last channel can be deleted.
- **No lock.** `channel` leaves `FIXTURE_KINDS`, so it is the patch's own
  and can be grouped, saved in a patch and spawned (§7). The lock stays on
  windows, All outputs and devices.
- **The starters** that feed a channel (cut-out, channel to the backdrop)
  bring their own new channel, like any other member. They no longer wire
  `channel.a` by name.
- **The switch spawn** wires the patch's channels, in letter order, into
  in1… (at most 8), with `switch.select` the picked one's place. With fewer
  than two channels it is not offered.
- **Drop a file on the canvas**: a new channel with the file in cell 1. Drop
  it on a channel node: into that channel's first free cell. This replaces
  the MEDIA page's intake (`_free_cells` across all channels goes).

## 6. The selection view is the whole editor

A selected channel's side pane holds everything the MEDIA page held for one
channel, in this order:

1. **The picture**, with its border coloured by status, the source id and
   clock, the playhead bar and its "missing" words when the slot's source
   is gone (this replaces the page-wide banner for that channel).
2. **The bin**: 16 cells as a 4 × 4 grid, which fits `SIDE_MIN`.
   - A click cues a cell, the same as a `slot` write.
   - A click on an empty cell, or **source…** on a full one, opens the
     **source picker** for that cell.
   - A right-click empties a cell.
3. **The transport and look**: the `media.<c>.*` rows (rate, jog, pos, loop,
   slot, fit, audio, gain), and black is clear's rows when keyed.

**The source picker** is the library, made a picker for one cell rather
than a page. It is a popup holding:

- the Shared / This Mac / Live tabs and search;
- Add file…;
- Copy to shared;
- on Live, Find NDI.

A pick lands through `ui_media.assign` (undoable) and closes the popup.

`ui_media.py` keeps the per-channel functions (`_bin`, `assign`,
`_selected`, the key rows, the thumbnails and the library rows), changed to
take a channel letter and a width. Everything page-wide goes: the grid,
`sel`, `_free_cells` and `_channels`. It becomes the module that draws a
channel's side pane and the source picker.

The picture needs the renderer to watch the selected channel. `r.media_watch`
becomes "the selected channel, if any". It stays a set.

## 7. Groups and saved patches

A group holding a channel saves it with its bin in the patch entry:
`{"kind": "channel", "bin": [...]}`, letter-free. Spawning the patch gives
the channel the next free letter and fills its bin.

This is what lets "a channel to the backdrop" and the cut-out starters
carry their own channel. It is also why `patches.VERSION` goes to 5.

## 8. The MEDIA page and the chip

**Recommended: the page goes.**

- The chip goes.
- The `media` section leaves `ui_pane.SECTIONS`.
- `ui.PAGE_KEYS` keeps `"media"` at index 3, because it is append-only, but
  it becomes a retired slot. A stored `ui.page` = 3 opens GRAPH, as the FX
  slot does (`ui_pane.RETIRED_SLOTS`).

What was page-wide goes here:

| was on MEDIA | goes to |
|---|---|
| missing-sources banner (all bins) | each channel's own picture says it; GRAPH's head line counts channels missing a source ("2 channels missing media"), which selects the first one when clicked |
| Find NDI | the source picker's Live tab (it is already there) |
| Send output N (NDI out) | the output node's selection view: it is a property of an output, and outputs are the environment's |
| the mixer line | SYSTEM, unchanged |
| the backdrop block | already removed by #577 |

`BackdropNode`'s chip goes with #577 or here, whichever lands second.

## 9. The renderer, the media package and NDI

- **The renderer** is unchanged in kind. It reads a channel by letter.
  `_channel_layer`'s and `MediaNode`'s check becomes "a letter of the
  alphabet that `Channels` holds". A channel that is not held reads black,
  as a missing source does.
- **`MediaSources`** is untouched. A source two channels name is still
  opened once a frame.
- **NDI in** is a source id in a bin (`ndi:<stream>`), unchanged.
- **NDI out** is per output, unchanged except where its button is drawn
  (§8).

## 10. Bindings, history, dream

- **Bindings.** No default binds a channel. A Learned row on
  `media.c.slot` works while `c` exists. When `c` is deleted, the row
  behaves as a row naming a deleted effect's param does today (to be
  confirmed in WP A). If `c` is spawned again, the row reaches it again.
  Because letters are kept, no `bindings.json` migrates.
- **Undo** carries the graph section (the entries) and the bins, so add,
  delete and undo restore a channel whole.
- **Dream and history capture** name no channel.
- **`pattern.media` and `view.media_*`** keep working through
  `channel_into`. The pattern node is being retired and nothing here is
  designed around it.

## 11. Work packages

Each is one PR, green on the fast tier, the slow tier, the type ratchet,
ruff and the prose audit, with ARCHITECTURE, DECISIONS and DEBT kept true.

| WP | what | rough size |
|---|---|---|
| **A — channels the patch has** (built) | the `channel` entry; `Channels.hold`; `params.declare_channels`; `_settle`; the alphabet; a filled bin keeps a channel on load; a new patch has `channel.a`; the picker adds the next letter, Delete removes (with what it fed said), undo; a channel is never idle; the switch spawn over the patch's channels; the starters bring their own channel; the MEDIA page draws only the patch's channels | done |
| **B — the patch's own** (built) | out of `FIXTURE_KINDS` (no lock; groupable); patch files carry a channel and its bin (a `media` key; no bump, an older build refuses it in words); a spawn lands it at the next free letter; `MediaTextures.keep` | done |
| **C — the selection view is the editor** (built) | picture, playhead, status, bin grid, source picker popup, transport and key rows in the side pane; `media_watch` follows the selection; a drop with no channel makes one; checked in the real app with drive-the-app | done |
| **D — the MEDIA page retired** (built) | the section, the chip and the page go; the `PAGE_KEYS` slot retired; GRAPH's **N channels missing media** chip; NDI send on OUTPUT (an output node goes straight to its section); `ui_media` cut to what C uses | done |

A and B could merge as one if the owner prefers fewer, larger PRs. C does
not depend on B.

## 12. Decisions (answered 2026-12-04)

| # | question | recommendation | owner |
|---|---|---|---|
| Q1 | **Ids:** keep letters (`channel.a`, then the lowest free letter; at most 26), or number them (`channel`, `channel.2`, …), which renames every saved media id and Learned binding? | **Letters.** Nothing on disk or in `bindings.json` moves, and performers already say "channel B". | letters |
| Q2 | **A new patch:** one channel `a`, unwired and empty, drawn on the canvas? | **Yes**, as asked. | yes (the ask) |
| Q3 | **An old file that uses no channel**: migrate it with no channel, or with `a`? | **None.** A loaded show has what it uses, and one spawn away is the picker. | not asked; recommendation applied |
| Q4 | **Delete on a channel feeding things**: delete it, cut its wires, and say what lost its picture (one undo step); or refuse while wired? | **Delete and say.** It matches Delete on any other source. | delete and say |
| Q5 | **Channels in groups and saved patches**: allowed, with the bin saved in the patch (so starters and patches can bring their own channel)? | **Yes.** Without it, a channel is still a special node. | yes, with its bin |
| Q6 | **The MEDIA page**: retire it whole (missing-media line on GRAPH's head, NDI send on the output node, the library as each channel's source picker)? Or keep a library page for browsing and filing media without a channel? | **Retire it whole.** Every library action is about putting a source in a cell. Copy to shared stays in the picker. | retire it whole |

## 13. Risks

- **The side pane's width.** The bin, the picture and the picker must fit
  `SIDE_MIN` (`test_pane_fit`). 4 × 4 cells at about 40 px fits. The
  library rows already clip.
- **Test churn.** The tests name `channel.a…h` freely, assuming all eight
  exist. WP A declares in the test helpers whatever a test wires, so most
  tests keep their letters and gain a declaration.
- **Hot reload.** `Channels` gains no field, but a reloaded `_settle`
  calling `hold` on an old `Channels` must work. A restart is said if not.
- **Two decks.** Deck 2's `Channels` must follow its own patch's entries,
  never deck 1's.

## 14. Not in this plan

- Shapes as many instances (another session).
- Retiring the pattern node (another effort).
- Any change to `MediaSources`, decode, the mixer or NDI internals.
