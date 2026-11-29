# Devices: the rebuilt test suite

Devices are every input and output the meta controller lists. That means the registry and its three frame slots, the shared devices.json, and each kind's adapter: the MIDI desks (APC40, generic, idle lights), every road for gamepads, the Leap hands and their DAW out, the bridge, midi-out sinks, OSC, point clouds and the Kinect. It also covers the display hotplug and the totem / poi experiments. The audit judged 1052 test functions (1278 cases) from 55 files against the 44 outcomes in `spec/devices.json`. This page describes what replaces them.

## Before and after

|           | functions | cases |
|-----------|-----------|-------|
| before    | 1052 (in 55 plan- and feature-named files) | 1278 |
| kept      | 774 | 961 |
| rewritten | 45  | 51  |
| cut       | 233 | 266 |
| **after** | **367 tests in 54 files** (364 built from the 819 survivors, 3 new) | |

Every one of the 819 surviving functions lands in exactly one new test. The built tests break down as 123 moved as-is, 202 merges and 39 rewrites. The rewrites carry the 45 reader rewrite notes, several of them folded into merges.

25 tests are `slow`:
- 6 are the GPU frames of the hands drawn in the scene.
- 1 is the poi guide's real GL render.
- 2 are the import walls (a subprocess, and a parse of every module).
- 1 walks every library patch.
- The rest come from tests whose originals add up to more than a second: the Joy-Con setup and flash timeouts, the Kinect queue and telemetry tests, the quit-with-a-busy-home tests, the turn cut-and-undo cluster, the abs-ops merge, the hand tape replays, and the first-pad-of-two merge.

Everything else belongs to the fast merge gate.

Readers flagged 15 outcomes the spec is missing. They are filed under the nearest spec outcome:
- The relative tape path and the library-root file go under devices.36.
- The own-io pointer goes under devices.6.
- The stick-as-dial and node-mode tests go under devices.25.
- The hands' turn rows on room lanes go under devices.29.
- The levelling refusals go under devices.30.
- The hands drawn in the scene and the mirror / flip go under devices.32 (ghost hands).
- The Kinect infrared / exposure sinks go under devices.35.
- "No performer row moves a meta param" goes under devices.21.

The spec has no outcome for drawing the hands. `test_hands_drawn.py` is filed under devices.32 and says so in its topic. A spec revision should give it an outcome of its own.

## Layout

```
tests/devices/
  test_one_device_fails_alone.py        6   devices.1, 2     guard, error lines, retry schedule (1 new)
  test_entries_and_list_changes.py      7   devices.3, 4     one device per entry, refusals, the watched list
  test_close.py                         6   devices.5        last listed first, best-effort, presses let go
  test_frame_slots_and_decks.py         8   devices.6        poll/learn/act, feed, send; pointers and decks
  test_schemes_and_ownership.py         3   devices.7, 8     schemes and wants from the registry; who owns bare rows
  test_coming_and_going.py              7   devices.9        said once, listeners once a frame, wanted devices
  test_sinks.py                        11   devices.10, 11   seeded once; effective values out, 14-bit, rate, DAW port
  test_bridge_in.py                     4   devices.12       ext lanes in
  test_midi_ports.py                    9   devices.13       CoreMIDI refusals, shared look, exact names, retries
  test_desk_dispatch.py                 7   devices.14       invariant vs layer, SHIFT per desk, desk log
  test_desk_ops.py                      6   devices.15       abs, abs14, rel, step, toggle, momentary, bend
  test_desk_pickup_and_fine.py         13   devices.16       pickup, catch, layer switch, load, reconnect, FINE
  test_desk_glide.py                    8   devices.17       desk.slew glides and what ends them
  test_desk_feedback.py                 5   devices.18       rings, LEDs, change gating, relight on load
  test_desk_holds_and_save.py           5   devices.19       holds, bank pads, the two-handed save
  test_desk_learn.py                    7   devices.20       desk learn candidates and the op heard
  test_apc40_profile.py                 5   devices.21       modes, fallback re-entry, default map
  test_idle_lights.py                   8   devices.22       when idle starts, what is a touch, yield_to
  test_pads_xbox_and_usb.py             5   devices.23       GLFW and the wired 360
  test_pads_sony.py                     9   devices.23       DualSense / Edge over hid and GLFW
  test_pads_nintendo.py                14   devices.23       Joy-Con / Pro: setup, flash, drift, wake, bursts
  test_pad_tapes.py                     3   devices.23       recorded pad tapes
  test_pad_roles.py                     5   devices.24       controller specs, pins, lent reader, layouts
  test_pad_rows_and_camera.py           3   devices.25       rows each frame and the steering pad's camera job
  test_pad_dial.py                      4   devices.25       a stick read as a dial
  test_pad_node_mode.py                 3   devices.25       node-mode map and its pushes
  test_pad_learn.py                     6   devices.26       learn pad
  test_pad_touch_and_motion.py          6   devices.27       touch:, motion:, natural pairs
  test_pad_outputs.py                   4   devices.28       pad sinks and output encodings
  test_hands_shaping.py                 7   devices.29       palm axes shaped, springs, pinch switches
  test_hands_box.py                     5   devices.29       interaction box and the sweep
  test_hands_rows.py                    7   devices.29       release, catch, gates, named addresses
  test_hands_learn.py                   4   devices.29       hand learn
  test_hands_dance_and_grab.py          6   devices.29       dance lanes, grab
  test_hands_leap.py                    4   devices.29       the Leap source
  test_hands_room_lanes.py              8   devices.29       room lanes: frame, cone, seam, NaN
  test_hands_turn.py                   14   devices.29       grab-clutched turn rows: wrap, cut, undo, re-point, save
  test_hands_json.py                    7   devices.30       hands/3 round trip, backup, bad entries, levelling
  test_hands_daw.py                     6   devices.31       DAW out layouts, encodings, rate, notes
  test_hand_tapes.py                    4   devices.32       tapes play as the camera
  test_hands_drawn.py                   6   devices.32       hands in the scene / layer (all slow, GPU)
  test_osc.py                           7   devices.33       OSC entry alone, axes, hits, learn
  test_point_clouds.py                  5   devices.34       PointCloud, the .npz, cloud devices
  test_kinect.py                        9   devices.35       cloud, pictures, placement, sensor faults
  test_kinect_requests.py               9   devices.35       requests on its thread, motor, sink rows
  test_device_list_roles.py            10   devices.36       roles never renumbered, merge, renames
  test_device_list_disk.py              8   devices.37       no frame-thread disk, unmounted drive, quit (1 new)
  test_device_list_seed_and_on_off.py   5   devices.38       config.toml seeds once, on / off per Mac (1 new)
  test_display_hotplug.py              13   devices.39       displays out and back, hold, retries
  test_control_window_and_rows.py       5   devices.40       control window, rows here vs the other Mac, uids
  test_totem.py                        13   devices.41       the totem
  test_poi.py                          11   devices.42       the poi
  test_poi_guide.py                     4   devices.42       the poi's guide
  test_import_walls.py                  3   devices.43, 44   one importer of adapters; liftable hands
```

## What each file proves

### The registry

- **test_one_device_fails_alone** (devices.1, 2): The guard test is kept as it was. A parametrized error-line test merges three: a missing hand tape, bad OSC entries and a refused hid open. The retry schedule and its equality with midi.Ports are merged into one test. A **new** test covers the slots the old tests never raised in: open, learn, act and send.
- **test_entries_and_list_changes** (devices.3, 4): The kinds-table test is rewritten so it no longer pins KINDS and the 27-sources count. One refusal test merges three: a duplicate role, a second hands entry and an OSC role on a fed scheme. The second-pad qualifier test merges three. The malformed-entry launch and watch tests become one parametrized test.
- **test_close** (devices.5): The close order. The pad let-go merges three tests (BACK held, the router raising, the USB reader joined). The desk merges its chase release with the generic-mode sysex.
- **test_frame_slots_and_decks** (devices.6): Slot order. "A press that completed a learn delivers no rows." One shim test covers bridge, hands and hands-on-registry; it is rewritten to drop the module-name check. One parametrized "deck 2 moves deck 2" test merges four: desk, pad, bank pad and learn.
- **test_schemes_and_ownership / test_coming_and_going** (devices.7-9): Schemes and wants are one test (three merged). Bare-row ownership with a generic box above the APC40 is one test. The every-library-patch walk is the one slow test here. For coming and going: said once with the control count, listeners told once a frame, an error never flaps, and the patch's wanted devices in words. The MIDI status test is rewritten without the LAYOUT count and line text.

### Sinks, the bridge and MIDI ports

- **test_sinks / test_bridge_in** (devices.10-12): One test covers the effective value going out after apply, through the bridge and through midi-out (three merged). Quantising is rewritten without the round-half-even pin. Also: change gating, the rate window, a reconnect resend, the room, bad entries, the hands-daw sink, and DAW port retries. In: both message forms on one lane, the 14-bit round trip, the ext source's life, and labels (rewritten to drop a retired-name check).
- **test_midi_ports** (devices.13): The four refusal tests merge into "words, no names, RtMidi untouched". Also covered: the slow retry and recovery, the real sandbox refusal, broken lists stopping only who needs them, the shared look, the source scan, exact before substring, and dead-port retries.

### The desk

- **test_desk_dispatch / test_desk_ops / test_desk_feedback**: Dispatch covers invariant against layered rows, SHIFT per desk, note-off, and the desk log (the helper test merges in). Each op has its own test. The abs-row merge is slow because the pattern-knob sweep takes over a second. Feedback covers rings showing the base, change gating, selection LEDs, and relighting on load (the hot-reload `_shown` part is dropped).
- **test_desk_pickup_and_fine** (devices.16): The 25 pickup and FINE tests become 13. The load-clears-catch test merges four and is rewritten without the private `_note_written` call. The second desk's layer test is rewritten without `_seen`.
- **test_desk_glide** (devices.17): The landing test merges three and is rewritten. It compares real knob messages at slew on and off, instead of reading private slew fields and `MidiIO._landing`. The slew-0 test is rewritten without the text() strings.
- **test_desk_holds_and_save** (devices.19): The hold and bar tests are rewritten so their times come from `midi.HOLD_S`, not pinned constants. The SAVE-held test merges four, including the ten-in-a-row repeat. The let-go-on-reconnect / cable / lost-desk test merges four.
- **test_desk_learn / test_apc40_profile / test_idle_lights**: One parametrized "learned op is the op the control spoke" test merges six: rel, abs14, rel64, abs and a note at once. The three fallback re-entry tests merge into one. The idle-light touch rules become one parametrized test (five merged). The APC40 idle redraw is rewritten to assert LED messages, not monkeypatched call counts.

### Pads

- **test_pads_*** (devices.23): The 67 reader tests become 31 across four files by road. The Nintendo file is the biggest and holds 3 slow tests: the silent flash, setup acks, and sleep and wake.
- **test_pad_roles** (devices.24): The joystick-pin test merges five. The lent-reader and hub tests merge four each. The layout test is rewritten to act through a press and a frame, not private `_totem_skip`.
- **test_pad_rows_and_camera / test_pad_dial / test_pad_node_mode** (devices.25): The camera job, a routed stick leaving it, the dial's sectors and modes, and node mode.
- **test_pad_learn** (devices.26): The totem / poi / layout skip test merges four and is rewritten to run real learns. The dead-pad half finally calls `dead.learn()`.
- **test_pad_touch_and_motion / test_pad_outputs** (devices.27, 28): The touch and motion lanes, the ports per model, and the output encodings. The challenger kept the byte-layout tests, so they land together in one encoding test.

### Hands

- **The hands files** (devices.29): 155 survivors become 55 tests in eight files: shaping, box, rows, learn, dance / grab, Leap, room lanes and turn.
  - The turn file alone takes 47 functions down to 14. Undo steps are one test (six merged, keep_open spy dropped). The cut under undo / load is one test (five merged, the `_turn_cut` peek dropped). Re-pointing is one parametrized test (eight merged).
  - The feel setup is rewritten without the param count. The layout publish is rewritten without the identity check.
- **test_hands_json / test_hands_daw / test_hand_tapes / test_hands_drawn** (devices.30-32): The /3 round trip merges four. The backup test merges four. One parametrized bad-entry test is rewritten to drop the /2 file case. One parametrized levelling-refusal test merges five. The DAW out covers layout, encodings, refusals, change / rate / hysteresis, and notes. Tapes cover record and replay, staleness, and never being levelled. The six drawn-hands tests are GPU frames and slow.

### OSC, clouds and the Kinect

- **test_osc / test_point_clouds** (devices.33, 34): The momentary let-go covers 0, silence, the row going, close and another button. That is five merged. Cloud tests are rewritten so they do not pin SYSTEM-line strings.
- **test_kinect / test_kinect_requests** (devices.35): The sensor-fault test merges four. The silent-sensor test is rewritten to prove a second sensor really opens. One sink-row test merges six and is rewritten to drop label strings. The video-mode test goes through `d.request`, not `_video_began`.

### devices.json, displays, totem and poi

- **test_device_list_*** (devices.36-38):
  - Roles: role-from-what-it-is merges five, order independence three, convergence four, renames four.
  - Disk: the unmounted-library and no-drive adopt tests are rewritten without the private `waiting` / `unwritten` structures.
  - Seeding: the broken-config test merges seven.
  - Two **new** tests: the board saying a stall after STALL_S (devices.37), and plugging a controller in adopting nothing until it is dragged to a player (devices.38).
- **test_display_hotplug / test_control_window_and_rows** (devices.39, 40): The 47 hotplug tests become 18. One test covers back-within-the-hold (four merged) and one the output-ordering scenarios (six merged). The refused-window test is rewritten without `_wont` / `_settle_at`. The twin-uid scenarios merge four.
- **test_totem / test_poi / test_poi_guide** (devices.41, 42):
  - Totem: one test for the skip set and rows (five merged), one for resets (four merged), and one for the totem and the poi sharing a pad.
  - Poi: one test for the screen box and depth (six merged). The off-1 g test is rewritten to assert only wrist and pan.
- **test_import_walls** (devices.43, 44): The OSC subprocess and the module parse are slow. The hands boundary is three tests merged into one.

## Gaps

No outcome is left unproven, so `gaps` is empty. Three facets that no surviving test reached get **new** tests:

- **devices.1**: a raise in open, learn, act or send. The old tests only raised in poll and feed.
- **devices.37**: the board saying a stalled drive after STALL_S, and the launch waiting at most LAUNCH_S.
- **devices.38**: plugging a controller in adopts nothing until it is dragged from the tray to a player.

Thin spots worth a look when the suite is built:
- devices.5: "the shared device list is closed" is only proven through the quit tests in test_device_list_disk.
- devices.43: the "importing app imports no midi / hid / leap / libfreenect" half only has the OSC subprocess check.

## Cuts (233 functions, 266 cases)

By reason, in functions (cases in brackets):

- **detail: 143 (149).** Tests that pin a constant, a private counter, source text or a helper's shape rather than an outcome. Examples:
  - `test_devicelist::test_a_quiet_list_costs_one_stat_a_look_on_the_worker` counts calls to private `_read`. The stalled-drive test holds the outcome.
  - `test_devicelist::test_main_takes_a_launchs_renames_before_the_devices_open` matches substring order in app.main's source.
  - `test_bridge::test_rate_zero_sends_every_frame_it_changes` is a config corner the spec does not state.
  - `test_device_wants::test_wants_builds_no_ports` is an internal cost choice.
- **duplicate: 45 (46).** The same outcome is proven by a kept test through a wider path. Examples:
  - `test_bridge::test_cc14_pair_is_msb_then_lsb_on_the_pair_channel` and `test_capacity` are covered by the encoding and dropped-slots tests.
  - `test_base_chase::test_a_cc_row_on_it_records_no_press_and_a_lost_desk_lets_go` is the cable-pulled test through a private call.
  - `test_clouds::test_an_off_cloud_entry_opens_nothing` is the generic off-entry rule.
- **dead: 19 (24).** Gone from the tree, or testing only the tests. Examples:
  - three hotplug flap tests that commit 1c89dd0 removed
  - `test_midi::test_transport_corner_is_the_clock`, which the corpus cut removed
  - `test_devicelist::test_time_is_only_a_ceiling_here`, which parses its own file
  - `test_clouds::test_the_fixture_is_what_the_committed_generator_writes`
- **history: 18 (39).** Old schemas and retired tables. Examples:
  - `test_bridge::test_bridge_is_off_by_default` reads the old [bridge] table.
  - `test_cloud_migration`'s loadable/12 to /13 migration.
  - `test_hands::test_an_old_hands_json_reads_as_before_and_is_not_rewritten_at_load` reads /1.
  - `test_gamepad::test_a_bare_pad_still_takes_the_first_present_joystick` is "as before plan 27".
- **insolvent: 8 (8).** Asserts nothing about the app. Examples:
  - `test_hands::test_hands_page_draws_live_and_offline` draws and asserts nothing.
  - two fixture-equals-constant checks in test_hands_dance and test_hands_grab
  - `test_devicelist::test_two_desks_of_one_name_are_one_to_mido_so_an_ordinal_could_open_nothing` tests mido, not the app.

The challengers changed 13 verdicts: 9 to keep (among them the two-handed save ten times, the Sony and Joy-Con byte layouts, the poi 3 g swing, and the stall watch) and 4 to cut.
