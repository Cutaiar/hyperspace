# Routing: the rebuilt test suite

Routing is how every source reaches a parameter. It covers the Binding rows, the referee, bindings.json, each deck's Router and its modulation graph, the shared sources, the motion kernels, the modifiers, and the players and pointers that pick which deck a controller acts on. The audit judged 412 test functions (498 cases) from 35 files against the 41 outcomes in `spec/routing.json`. This page describes what replaces them.

## Before and after

|           | functions | cases |
|-----------|-----------|-------|
| before    | 412 (in 35 plan- and feature-named files) | 498 |
| kept      | 275 | 338 |
| rewritten | 21  | 21  |
| cut       | 116 | 139 |
| **after** | **171 tests in 23 files** (164 built from the 296 survivors, 7 new) | |

Every one of the 296 surviving functions lands in exactly one new test. The 164 built tests break down as 78 moved as-is, 65 merges and 21 rewrites. One test is slow: the AST walk for routing.40, at about 2 s. Everything else belongs to the fast merge gate.

## Layout

```
tests/routing/
  test_push_position_turn.py    8   routing.1-3        push from the published rest, position across the throw, turn (1 new)
  test_when_a_row_acts.py       4   routing.4, 6       dormant rows, gates, routes onto meta / unmodulatable params
  test_macros.py                6   routing.5, 26      depth subscribers scale routes, base subscribers follow the knob
  test_modulation_graph.py     10   routing.7-10       dependency order, loops cut with a note, delays, plan rebuilds (1 new)
  test_modifiers.py            17   routing.11-13      each kind's arithmetic, the mod:<n> lane, modifiers in the patch
  test_one_performer.py         6   routing.14, 15     Owned, replace_owner, first performer wins on load
  test_meta_boundary.py         4   routing.16         no patch row on a meta param by any door
  test_bindings_file.py        11   routing.17-19      meta rows only, no backup no rewrite, bindings/3 brought forward
  test_rows_saved.py            2   routing.20         a row and its motion round-trip
  test_keys.py                  3   routing.21, 22     a key fires only its chord; act by kind
  test_pad_buttons.py          14   routing.23         momentary, hold, skip, learn presses; per pad; per deck
  test_pad_pairs.py             9   routing.23, 29     pair:<+>/<-> lanes, poles, resolution
  test_midi_desk.py             9   routing.24, 25, 27 dispatch by device and layer, set_desk, lights (1 new)
  test_sinks.py                 3   routing.28         sink rows and what they read
  test_sources.py               6   routing.29, 30     grammar, qualified addresses, each deck's own layer and clock
  test_motion.py               14   routing.31-33      pole/follow/spring kernels, a row's feel (1 new: copy carries motion)
  test_players.py              11   routing.34         roles to players, addresses, players.json, the controller list
  test_player_undo.py           9   routing.34         a move or give as one meta undo step
  test_decks_and_pointers.py   13   routing.35         pointers, what follows a player, totem / poi / camera per deck
  test_factory_table.py         6   routing.38         the factory table and bindings.default.json (1 new)
  test_pinch.py                 1   routing.36         new
  test_legacy6.py               1   routing.37         new
  test_import_walls.py          4   routing.39-41      import walls, the one modulate call site, the leaves
```

## What each file proves

- **test_push_position_turn**: three old tests merge into one push test, covering the row rest, the published rest and `rest_of`. Also here: lane / CEIL, idle envelope and sequencer lanes, and a parametrized position test (whole throw, depth fraction, clamp). A **new** test covers the turn arithmetic, which nothing proved before: the shortest change, wrap against clamp, and a first frame that only reads. The two kept turn tests only cover moving between decks.
- **test_when_a_row_acts**: dormant rows, and a route on an unpublished scheme. One gate test merges three (closed and open gate, fed sources only, a threshold lane opening it). The meta and band-threshold "does nothing" tests are rewritten so they no longer read `router._movers`.
- **test_macros**: a hand on a macro scales its depth subscriber that same frame (two tests merged). Also: scale migrating to a depth subscriber, patch-param scales refused, zero-crossing ranges, the subscriber following its row, and base subscribers along their fader (two merged).
- **test_modulation_graph**: one test for dependency order. It is rewritten to assert the order and that the plan is cached, not the edge tuples. One parametrized test covers loop cutting (route, modifier, scale and macro-sub loops, three merged). Also: the one-frame-late delay, stays_cut, runtime edits and the mod vector. A **new** test checks that the plan is rebuilt for each input it depends on, and only then.
- **test_modifiers**: one test per kind. The two smooth tests merge into one. The energy-times-band chain is rewritten inline, without ui_routing helpers or a fixture file. Also covered: the lane, NaN and afresh rules (the `_mod_states` peek is removed), modifiers living in the patch, bad entries, and undo steps.
- **test_one_performer / test_meta_boundary**: the referee's doors one test each. On the meta side, six refusal tests across four old files merge into one parametrized "no patch row on a meta param by any door" test.
- **test_bindings_file**: the meta-rows-only file test merges three. The backup and schema tests are rewritten to start from a bindings/3 file and to drop the schema-1/2 lines. The bindings/3 forward moves are merged by rule: once with a backup, old factory pad layouts, and the owner's rows left alone.
- **test_rows_saved**: one parametrized round trip over row kinds (four merged) and one motion round trip (three merged).
- **test_pad_buttons / test_pad_pairs**: 42 pad tests from six files become 23. There is one test per rule of routing.23: momentary release, a lost pad, two presses on one param, skip, a removed row, the hold timer, Edge hold-to-save, learn presses, two pads apart, and a press ending on its own deck (five merged, including the undo case). Pair lanes have their own file.
- **test_midi_desk**: dispatch by role, rewritten to drop the describe() string, plus reserved controls and set_desk. The three Generic-mode put-back tests merge into one. They are a devices.21 rule, the challenger kept them and they land here with their fixtures. A **new** test covers the light rule for routing.27, which only the solo-row echo touched before.
- **test_motion**: the kernels to the bit (pole and follow merged, three spring tests merged) and the feel of a row. Three tests are rewritten to stop reading `_movers` or `_felt`. A **new** test covers copy carrying the motion memory (routing.33).
- **test_players / test_player_undo / test_decks_and_pointers**: test_players.py had 106 functions and is split three ways by subject. The reader-flagged outcomes are filed under the nearest spec outcome: the controller list and player undo under routing.34, and totem, poi and camera-job per deck under routing.35. The 25 undo tests become 9: one step and the file, duty back as duty, the unplugged refusal (four merged), the reopen grace (five merged), and the board versus a section.
- **test_factory_table**: real params only, rewritten without the 23+17+4+1 counts. Also: the default file equals the code, reserved rows, and the factory pad rows (four merged). A **new** test covers `register_desk`.
- **test_import_walls**: three wall tests merge into one parametrized test over routing.py and routing_sources.py. The two leaf tests become one, rewritten to drop the MODULES order and the target counts.

## Gaps

None are left under `gaps`. Four outcomes had no surviving test, and each got a **new** test:
- **routing.33**: copy carries the followers, modifier memory and turn reading.
- **routing.36**: the pinch, taken once and stale after STALE_S, with no AppKit.
- **routing.37**: Legacy 6 parity, on a short synthetic trace rather than the cut golden sweep.
- **routing.27**: the light rule. Before this, only the solo-row LED echo touched it.

Three more new tests cover outcomes that were only partly proved:
- routing.3: the turn arithmetic.
- routing.10: what triggers a plan rebuild.
- routing.38: register_desk.

These outcomes are still covered only in part, and the next pass should extend them:
- routing.2: a text param is never positioned.
- routing.24: surface-page and node-mode precedence, and `active()`.
- routing.29: the order in which continuous schemes are offered.

## Cuts (116 functions, 139 cases)

- **history (62 cases)**: one-off migrations and tools whose job is done.
  - test_calm_lanes.py, all six: tools/calm_lanes.py, a one-time rewrite of the owner's library.
  - test_routing.py: schema-1/2 and midi_map migrations, and the plan-13 theme rename with its hard-coded note counts.
  - Thirteen test_routing.py functions (legacy6 golden traces, hand presets, corpus walks) are no longer in the file. The unit file was stale for them.
  - test_desk_trust.py, test_desk_faders.py, test_sinks.py: pre-plan-24 and old send-list seedings.
- **duplicate (32 cases)**: the same rule proven again with other rows.
  - test_pad_learn.py: the bank-rows layout remap, three owner-row variants, and a second hold-after-HOLD_S.
  - test_routing.py: the audit_2 and audit_4 Owned repeats, and four single-row bindings remaps whose mechanism the crossfader test proves.
  - test_players.py: every_phase_stays_on_its_deck, and the give-while-gone undo (cut on challenge).
- **detail (31 cases)**: wording, catalogues and wiring that no outcome holds.
  - describe() and row_words strings: test_paired_axes.py::test_the_words, test_routing.py::test_router_describe_uses_the_adapters_names.
  - Internal tables: modifier KINDS, the SPRINGS table, APC remap consistency.
  - Constructor details: keyword-only Sources, weakref tables.
  - Panel UI: the feel chip cycle, the pair-consent modal.
- **dead (8 cases)**: the modifier strip ROUTING no longer draws, four test_on_off_air.py functions gone from the file, and the corpus walk and retaper tool tests gone with their code.
- **insolvent (6 cases)**: tests that cannot fail or exercise nothing.
  - Three test_players.py tests that grep app.main's source text.
  - An always-true `describe(...) or describe(...)`.
  - legacy_planedrive compared with its own formula.
  - A test of the test file's own `_crosses` helper.

Challenges overturned seven readings: six to keep and one to cut. The six moved to keep are the Generic-mode re-entry and the CC knob, the Joy-Con SL/SR and Edge layout save, the 10-14 pad layout, and `controller_of`. The one moved to cut is the give-while-gone undo.
