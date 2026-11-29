# modulators: the rebuilt test layout

The modulators part covers the tap-tempo clock, the LFO bank, the AHDSR envelope bank and the
five-lane sequencer. Its tests are currently spread over 10 files. Most of those files are named
after the module or the plan that added them (`test_plan31_review.py`, `test_plan31_wiring.py`,
`test_person_words.py`, ...). The new layout has 11 files, one per thing the part does.

## Before and after

| | functions | cases |
|---|---|---|
| before | 136 | 169 |
| kept | 117 | 143 |
| rewritten | 3 | 3 |
| cut | 16 | 23 |
| **rebuilt tests** | **89** (31 fewer than the 120 survivors, through merges) | |

How the 89 were built: 61 moved as they are, 25 merged, 3 rewritten, 0 new. Every test is in the fast tier. None of them renders a GPU frame or
walks the library, and the "two second stall" tests use simulated time.

## Layout

```
tests/modulators/
  test_tempo_clock.py          3   taps -> BPM; a tempo change never moves the downbeat   (1, 2)
  test_trigger_and_reset.py    6   global trigger and per-LFO reset land on phase 0        (2, 3)
  test_lfo_wave.py             9   shapes, depth, Hz, divisions, phase knob, sync switch   (4, 5)
  test_bank_membership.py     13   stable ids, gaps go dormant, caps, parse/set/undo/load  (6-9)
  test_bank_stepping.py        5   per-voice node stepping, same-frame chains, publish     (10, 11)
  test_envelope_shape.py      10   stages, curve, hold, one-shot, velocity, amount, beats  (12, 15)
  test_envelope_notes.py      12   timed fires, closed form, gates, legato, owners, modes  (13, 14)
  test_sequencer_grid.py      12   step timing, swing, length, mute, gate, stall, nudge    (17, 18)
  test_sequencer_transport.py  7   run/stop, restart, global trigger, seq: lanes           (19-21)
  test_knobs_as_params.py     11   declare/persist/modulatable, gate edges, the pattern    (9, 16, 22, 23)
  test_boundary.py             1   each module imports only its allowed leaves             (24)
```

## What each file proves

- **test_tempo_clock**: a tap burst sets the BPM from its last eight intervals, with the gap,
  same-instant and clamp cases in one parametrized test. A BPM change from a tap, a re-tap
  after a trigger at any nudge, or the panel's set_bpm leaves `beat(t)` continuous, so a
  running synced LFO changes rate but stays in its place.
- **test_trigger_and_reset**: the trigger puts beat and every synced phase at exactly 0
  whatever the nudge, and leaves Hz LFOs alone. A trigger or reset that arrives after the
  LFO's step is held and reads exactly 0 on the next step. A reset touches only its own LFO.
- **test_lfo_wave**: `u = 0.5 + 0.5*depth*wave` for each shape. Random holds one value per
  cycle. Hz mode integrates `rate*dt` and a division reads `beat*ratio`. Switching sync
  continues into Hz and lands on the clock going into a division.
- **test_bank_membership**: ids are stable, so removing LFO 2 leaves LFO 3 on lfo:2. A gap
  publishes NaN, and a route left on it goes dormant (one test covers both an LFO and an
  extra envelope). No removed id is ever reused. Adds past 16 voices or id 64 are refused,
  and envelopes 1-5 can never be removed. Membership survives parse, set, undo, save/load
  with gaps, and an old patch that has no membership keys.
- **test_bank_stepping**: when one voice owns another voice's knob (LFO to LFO, envelope to
  LFO, LFO to envelope), the change lands the same frame. A seq lane on env.N.fire starts the
  note that frame. The lfo lanes publish in range.
- **test_envelope_shape**: the stages land on time through one shared curve. Hold at its
  bottom gives an ADSR. One-shot releases itself. The peak follows velocity sensitivity, and
  amount scales the level live. Beats mode follows the BPM and ignores trigger and nudge.
- **test_envelope_notes**: the level is a closed form of time. A fire stamped between frames
  renders exactly. A fire with no stamp lands at 0 on the next step. Early stamps are clamped,
  and time never runs backward. Gate lengths release their own note, legato re-attacks from
  the level showing, and a note keeps the mode it was fired with. Stopping the sequencer
  releases only the notes the pattern opened.
- **test_sequencer_grid**: each step fires exactly once at its exact clock time at any frame
  rate, in order across a slow frame, with swing, length wrap, mute and seq.gate. A stall
  fires only the current step, a backward nudge never fires a step twice, and a span change
  waits for the next boundary.
- **test_sequencer_transport**: the global trigger fires step 0 that frame. seq.restart shifts
  only the grid, and when pressed while stopped it waits for run. Stopped means silence and a
  None playhead, and the stop edge releases each lane once. The seq: lanes carry velocity on
  the firing frame only.
- **test_knobs_as_params**: every LFO and envelope knob is a modulatable, persistent param,
  and the triggers can be owned. tempo.tap is dormant to a performer and the BPM stays out of
  the patch. The gate toggle acts only on edges. The sequencer's grid params stay in sync,
  persist as the pattern (transport excluded), and a lane on a missing envelope fires nothing.
- **test_boundary**: one parametrized import walk over modbank, tempo, lfo, envelope and
  sequencer.

## Notable merges and rewrites

- 4 import-walk tests, spread over 4 files, became 1 parametrized test.
- The three `test_plan31_review` "mode switched mid-note" tests became
  `test_a_note_keeps_the_mode_it_was_fired_with`.
- The three "stop leaves X alone / releases Y" review tests became one stop-frame test, so a
  single setup checks pattern-owned, pad-owned and hand-fired notes.
- Rewrites drop display text: the `.text()` readouts in `test_the_knob_params_write_the_voice`
  and `test_register_declares_the_tempo_group`, and the refusal sentences in
  `test_the_refusal_names_the_count_or_the_ids`. The rewritten tests assert only
  `can_add()` / `refusal() is not None`.

## Gaps

None. Every one of the 24 outcomes has at least one rebuilt test. The four severity-3
outcomes (6 stable ids, 8 membership round-trips, 9 knobs as params, 22 the pattern)
each have several tests.

## Cuts (16 functions, 23 cases), by reason

- **duplicate (9 cases)**: another kept test makes the same claim.
  - `test_tempo.py::test_three_taps_at_140_read_140`: the simplest case of the eight-tap rule.
  - `test_tempo.py::test_a_tap_after_the_trigger_keeps_the_beat_continuous`: the
    parametrized re-tap test covers it at every nudge.
  - `test_plan31_wiring.py::test_a_lane_on_a_missing_envelope_fires_nothing`: weaker than
    the review test of the same claim.
  - also: `test_negative_curve_is_fast_out_of_the_corner`, `test_a_one_shot_ignores_the_gate`,
    `test_the_epoch_starts_at_zero_and_counts_triggers`,
    `test_run_on_with_no_restart_still_waits_for_the_next_boundary`,
    `test_a_gate_note_switched_to_one_shot_still_releases`, `test_lfo_boundary.py::test_they_run_with_no_host_at_all`.
- **detail (5 cases)**: these pin things the spec lists as not outcomes.
  - `test_person_words.py::test_the_banks_refusal_says_what_truly_frees_an_id`: the
    refusal's wording.
  - `test_sequencer.py::test_a_hot_reload_swap_keeps_k_last_and_fires_nothing_twice` and
    `test_an_instance_from_before_the_runtime_state_existed_still_steps`: hot-reload
    convenience.
  - `test_tempo.py::test_tick_is_the_default_time`: an API default tied to the LED blink.
  - `test_envelope_boundary.py::test_it_runs_with_no_host_at_all`: a fake-clock rerun of
    the stage tests.
- **history (8 cases)**: `test_plan31_wiring.py::test_anything_of_plan_31_saves_in_six`
  pins the loadable schema string and a plan name. That schema belongs to the library part.
- **dead (1)**: `test_plan31_wiring.py::test_seq_demo_is_the_pattern_and_plays_once_play_is_pressed`
  no longer exists in the file.
