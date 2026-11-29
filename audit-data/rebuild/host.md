# host: the rebuilt suite

The host is app.main and app.frame, plus everything around the loop: where windows open,
the display rows, pacing, the decks and the crossfader, hot reload, the watchdog, the ways
out, the GRAPH canvas replay and the headless rig.

## Before and after

| | before | after |
|---|---|---|
| files | 17 (`tests/test_app_*.py`, `test_deck*.py`, `test_displays.py`, `test_placement.py`, `test_replay.py`, ...) | 14 under `tests/host/` |
| test functions | 383 (259 keep, 22 rewrite, 102 cut) | 199 |
| how they are built | | 119 as-is, 61 merge, 16 rewrite, 3 new |
| slow tier | | 13 (subprocesses, real GL frames, a real Mac's caffeinate, a 2 s fader test) |

All 281 tests that survived the audit land in exactly one new test. The 102 cut tests land nowhere.

## Layout

```
tests/host/
  test_frame_order.py            18  the frame's order, crossfader first, guards, off-air pass, bands
  test_keys_and_mouse.py          8  Q / Esc / Cmd+R / Cmd+[ ], depth ride, mouse on output 1
  test_leaving.py                14  one teardown and its order, Ctrl-C, keep-awake
  test_boundary.py                6  gated adapters, cold-module imports, dial readings from config
  test_hot_reload.py             14  watched list, re-class on save, broken saves, target list
  test_watchdog.py               11  stall log, render errors and stalls, never stops the show
  test_placement.py              24  where windows open, screen names, windows.json, GRAPH zoom
  test_display_rows.py           25  display rows, displays.json merge, library away, seed, which library
  test_windows_and_presenting.py 19  opening outputs, hidden root, presenting, pacing
  test_on_air.py                 12  on-air side, crossings, timed fades, hand moves, refusals
  test_fade_picture.py           15  off-air draw and mix, panel backdrop, warm draw
  test_decks.py                  20  Deck.build, deck beside, pointers, copy, dream lend, media, camera undo
  test_graph_tap.py              12  panel:graph replay and grab
  test_headless.py                1  resave through the headless rig (new)
```

## What each file proves

- **test_frame_order** (host.1-4, 44, 45): the frame log matches ARCHITECTURE section 2's order.
  The crossfader's tick comes first. This is now proved by running the frame, where the old
  test indexed into app.frame's source. Each guarded block records its error and the frame
  goes on. The off-air deck runs after the on-air one and reads this frame's meta. The bands
  go to the renderer as out / CEIL and never raise. One new test covers the crossing, the
  re-root and the world step (host.44).
- **test_keys_and_mouse** (host.5, 6): keys fire on the edge from either window, but not while
  imgui is typing. Q quits and Esc never does. Cmd+R claims R. Cmd+[ and Cmd+] walk the page
  history. The depth ride works in octaves. A wheel zoom keeps the point under the cursor,
  even with the zoom pinned. The mouse drives its pointer's deck.
- **test_leaving** (host.7, 8, 10, part of 9): close_all runs in order and survives a raising
  close. Windows are destroyed before terminate, root last. Media and a stuck transcode exit
  within 2 s. Every Ctrl-C rule is covered: the backstop, another caller's timer, the double
  tap, the hard exit, SIGTERM untouched. The caffeinate tests are here too.
- **test_boundary** (host.11, 12): no gated adapter is imported; a shut gate opens nothing; a
  broken adapter is a note. The placement and displays import walls. The dial launch readings
  are filed under host.42 (see the spec note below).
- **test_hot_reload** (host.13-16): MODULES is every module but the cold core, in dependency
  order. A save re-classes live objects, backfills dataclass fields and keeps Enum identity.
  A module that was never imported is skipped. Broken saves are refused once with file:line.
  A refused target or a raising hook strands no other. Every swap target lives in a watched
  module.
- **test_watchdog** (host.18-20): one stall entry per stall, including a GIL-holding stall via
  faulthandler, plus SIGUSR1. A render error is logged once and bannered. A render stall
  names why. One dark output is a warning; all dark is a stall. GL errors are told.
- **test_placement** (host.21-23, 25): the fallbacks run in order (config screen, remembered
  rect, default spot), each with a note. Screen names are exact and whole, with ordinals
  across the desk. windows.json is atomic, a bad entry costs only that window, and the exits
  save windowed rects by display label. GRAPH's first zoom follows display height.
- **test_display_rows** (host.26-30, 47): a display has one target and the control window goes
  to one display. Two Macs converge on displays.json without ping-pong, and an unreadable
  file is never written over. With the library away the show runs on this Mac's copy and no
  frame blocks. The seed comes from config.toml once per Mac. The library opened is never the
  home by mistake. --laptop leaves the rows alone.
- **test_windows_and_presenting** (host.24, 31-33): a later output that fails is not opened
  and is said, while a failure of output 1's presenter stops the launch. The hidden root
  draws and flushes before any present. A raising present holds that window's last frame.
  Pacing: the first live window paces, the loop is held near 240 Hz, falls to 60 Hz with no
  display, and a healthy loop never waits.
- **test_on_air** (host.37-39): on air follows the fader's side with no flap at the middle. A
  crossing moves players, keys and mouse, and latches undo. A timed fade runs over its
  seconds; 0 s is a cut with no undo step. A real hand move ends the fade, jitter never does,
  and a second ask does nothing. The mix controls are clamped, unsaved meta params. A bank
  load is refused between the ends.
- **test_fade_picture** (host.34, 35): at the on-air end the off-air deck draws nothing. Above
  it, the off-air deck draws first at each output's size. The mix is linear and comes before
  the dim (real GL). A raising off-air draw or warm draw costs the on-air picture nothing.
  Covers the backdrop and inset rules and the warm draw.
- **test_decks** (host.36, 40-43, 46): Deck.build's refusals. The rewritten wiring test steps an
  envelope and the sequencer through a built deck; this is the challenger's break, and it
  replaces a source-text check. The deck beside writes nothing. Pointers move one at a time.
  The copy covers running state, the chase ledger and the empty deck. The dream is lent once
  per fade. Media is read once a frame, and only the deck on air is heard. One new test covers
  camera undo carrying the fractal framing (host.43).
- **test_graph_tap** (host.49, 50): only GRAPH's own draw list is replayed, with scissors and
  projection mapped onto the tap. The grab runs only when wanted; a torn begin or draw is
  aborted; the viewport is restored; the backend names are checked. A held frame survives
  later grabs and a resize.
- **test_headless** (host.48): one new test. resave returns the app's own save bytes and
  writes nothing outside the scratch folder.

## Gaps

- **host.17** (severity 1): a hot class adds nothing to the object layout, and the library
  views' slots sit on hot_slots.py. No test proves it and none was designed. A test would
  reload library.py over a live deck and check that every library view is re-classed with
  no layout refusal.
- **New tests for outcomes nothing proved**: host.43 (camera undo with the fractal framing),
  host.44 (crossing, re-root and world step after the integrator) and host.48 (headless
  resave).
- **Thin outcomes**: host.20, 30 and 39 rest on one test each, and host.9 on the Cmd+R key
  test plus the teardown tests. No test execs a restart.
- **Spec note**: the readers raised two outcomes the spec lacks (both `new.1`):
  - the gamepad dial launch readings come from config.toml; filed under host.42 here;
  - a frozen panel:graph frame keeps its pixels; filed under host.50 here.

  Both deserve their own outcome ids.

## Cuts (102)

- **detail, 75**: tests of wording, private helpers or panel presentation that a correct
  change breaks. Examples:
  - the SYSTEM page and header strings ('deck 2 · off air', NO_RENDER), which belong to the
    panel part;
  - `test_pet_is_a_float_write`: a private field;
  - `test_a_quiet_file_costs_one_stat_a_look`: counts private reads;
  - `test_the_cap_stays_under_what_a_window_cannot_use`: constant values, which the spec puts
    under not_outcomes;
  - `test_the_build_keeps_mains_order`: string-indexes Deck.build.
- **dead, 70**: functions no longer in the files. Most went in the corpus cut (1c89dd0), for
  example `test_copy_then_xfade_1_is_deck_1_at_0`, `test_no_meta_param_jumps_at_the_middle`
  and `test_the_app_starts_with_knob_smoothing_at_80_ms_and_a_show_keeps_its_own`. The
  challenger confirmed these. Several were real-GL proofs of host.34, 35 and 40. The kept
  fade and copy tests now carry those outcomes, but the byte-equal "copy then fade lands on
  the same picture" check is gone.
- **duplicate, 13**: proved elsewhere. Examples:
  - `test_outputs_is_watched_before_render` is one pair of the full dependency-order check;
  - `test_the_default_limit_is_two_seconds` is covered by the stall boundary;
  - `test_the_one_dream_worker_is_lent_for_the_fade_and_back` is covered by the lend-once
    tests.
- **history, 4**: plan-era greps for retired words, for example `test_no_old_words` and
  `test_main_moves_nothing_and_calls_no_verb`.
- **insolvent, 3**: they assert source substrings or a constant against itself and run
  nothing, for example `test_main_puts_the_meta_wires_on_both_renderers`.
