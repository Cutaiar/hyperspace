# Audio: the rebuilt test suite

The audio part covers the sound source (mic capture, file playback, or listening to the media mix), the ring the engine drains once a frame, the Web-Audio-equivalent FFT, and the N-band analyzer whose lanes every `lane:` route reads. The audit judged 96 test functions (109 cases) against the 22 outcomes in `spec/audio.json`. This page describes the suite that replaces them.

## Before and after

|            | functions | cases |
|------------|-----------|-------|
| before     | 96, in 10 files (plan- and feature-named: test_analyzer, test_audio_mix, test_core, test_video_sound_path...) | 109 |
| kept       | 83 | 96 |
| rewritten  | 1  | 1  |
| cut        | 12 | 12 |
| **after**  | **63 tests in 15 files**: 60 built from the 84 survivors, 3 new | |

Each of the 84 surviving functions lands in exactly one new test. There are 13 merges and 1 rewrite. Two tests are slow: the bit-exact reference test (about 1 s over three clips and two cadences) and the MANUAL trim sweep (about 7 s). Everything else stays on the fast merge gate. The heaviest fast tests are the golden-trace and video-sound-path ones, at about 0.5 s each.

## Layout

```
tests/audio/
  test_reference_parity.py   3  audio.1            bit-exact vs LegacyChain (slow); golden traces; FFT front end
  test_lanes_in_range.py     4  audio.2, 3         finite in [0, CEIL); gated band = 0; strip moves lane; soft_ceil
  test_normalisation.py      2  audio.4            MANUAL trim monotonic (slow); AUTO default
  test_band_layout.py        7  audio.5-8, 10, 11  round trip/refusal, apply_layout, add/remove/move, retune, coupling, curve tags*, saved indices*
  test_band_weights.py       6  audio.9            edges/centre_q, curve shapes, narrow band, bin rounding, Balanced
  test_spectrum_history.py   2  audio.13           history columns and cadence; band_curve on its axis
  test_scenes.py             3  audio.12           complete strip per band; strip keys only; every shipped scene
  test_band_controls.py      6  audio.5, 6, 12     scene combo, reset/undo, band.* params rebuilt, preset reload
  test_analyzer_words.py     3  audio.10, 5        "analyzer" on every surface; non-text group; saved ids
  test_engine_frame.py       5  audio.14, 15, 21   ring, drain order, FFT feed, callback-only-copies, publish*
  test_sources.py            3  audio.17, 18       switch keeps tuning; open failures; stop
  test_file_playback.py      4  audio.19           attach rate/duration, position and loop, pause, restart
  test_devices.py            4  audio.20           default pick, lazy scan, rescan by name, failed scan
  test_listen_to_the_mix.py 10  audio.16           mono mix in the ring, clip, stall, tap release, video sound path
  test_import_boundary.py    1  audio.22           the stack imports only itself, tapers and motion
                                                    (* = new test)
```

## What each file proves

- **test_reference_parity**: the legacy six-band layout matches the frozen LegacyChain frame by frame. The two golden-trace checks (gate-prover means, brickwalled sd at dyn 1/0) become one parametrized test. The challenger kept them for a real reason: LegacyChain imports the same `bands` constants and `Analyser`, so only a recorded trace can catch a drift in a constant both chains share. A third test checks the AnalyserNode front end: the tone bin and 0.15 smoothing.
- **test_lanes_in_range**: the 16-band sweep and the three-clip headroom check merge into one parametrized ceiling test. Also here: the gate prover (an empty band reads exactly 0), a strip value reaching its lane, and the soft_ceil properties.
- **test_normalisation**: MANUAL trim is a plain monotonic gain, and a scene with no `norm` lands AUTO. Not proven: that switching back to AUTO resumes from trackers that kept running (see gaps below).
- **test_band_layout**: round trip and refusals, state kept by index, add/remove/move leaving the other bands alone, retune in place with the coupling recomputed, and lanes that do not depend on strip order. Two tests are **new**. One covers curve_index: any-case tag, Curve, index, and an out-of-range index refused. The other pins the shaper/curve/norm order, which the spec calls a file format and which nothing tested.
- **test_band_weights**: everything about where a band listens, kept one test per facet. Each facet is a different formula.
- **test_spectrum_history**: the HIST_T log columns, their cadence, the floor, and band_curve.
- **test_scenes**: a scene lands a complete strip. The "rows past the layout" and "partial preset" tests merge here because both check that defaults fill what the scene lacks. `test_loadables_load` is rewritten without the `len(SCENES) == 11` inventory.
- **test_band_controls**: the analyzer as the panel drives it, through control and the registry. There are three merges: scene/strip landing plus combo; reset-all and its undo; and add/remove/move rebuilding the band.* params, with the one_mirror two-deck check folded in. The meta-param key/pad test lives here too.
- **test_analyzer_words**: seven "says analyzer" tests become one test parametrized over the surfaces (record, refusal, section head, graph node, route row, desk, trash). Two non-text-group tests merge into one. The saved ids test stays.
- **test_engine_frame**: the ring and once-a-frame drain, plus the only test of audio.15 (callbacks only copy). One test is **new**: `publish` sets the lane labels to the band names and sets no rests (audio.21 had no test).
- **test_sources / test_file_playback / test_devices**: three open-failure tests become one parametrized test. The two "scan once" tests merge. Everything else moves as-is under a plain name.
- **test_listen_to_the_mix**: there are five merges: mono mean with gains; silent and stalled mix; tap release plus the toggles; and the video sound path pairs (on-air, and off-air or a non-mix source).

## Gaps

None are listed under `gaps`. The three outcomes with no test got **new** ones: audio.10 (curve_index, severity 3), audio.11 (index order) and audio.21 (publish). Some outcomes are only partly covered, and the next pass should extend them:
- **audio.4**: switching a band back to AUTO resumes from trackers that kept running.
- **audio.6**: "no band past 16" is checked, but "a band added with no f goes into the widest log gap" rests on one case.
- **audio.16**: stopping leaves the mixer alone when the mixer holds another engine's ring. With no mixer, start_mix refuses and stays off.
- **audio.18**: the rule that nothing is ever raised is checked only on the three failure paths in the test.

**Outcomes the reader proposed (spec_missing).** Their tests are placed under the nearest audio outcome. The validator accepts only spec ids, so each one is filed under an audio outcome. Consider moving them to their owning parts:
- new.1, the panel's band params, combo and undo (10 tests): `test_band_controls.py`, under audio.5/6/12. This is a panel/registry outcome.
- new.2, the analyzer's words (10 tests): `test_analyzer_words.py`, under audio.10/5. This is a panel outcome.
- new.3 and new.4, a raising ring and a pre-tap mixer after a reload: `test_listen_to_the_mix.py`, under audio.16. These are media outcomes.
- new.5, a key or pad moving a meta param: `test_band_controls.py`, under audio.11. This is a registry outcome.

## Cuts (12 functions, 12 cases)

- **duplicate (6)**: proven elsewhere with less setup.
  - test_audio.py::test_transport_position_math sets private transport fields. The pause and playback tests prove the same thing through the stream.
  - test_audio.py::test_loopback_detection: the loopback pick is proven through the engine's device list.
  - test_audio_boundary.py::test_the_chain_runs_with_no_host_at_all: the 16-band sweep is stronger.
  - test_audio_mix.py::test_the_engines_mix_rate_is_the_mixers, test_core.py::test_dynamics_recovery, test_video_sound_path.py::test_the_analyzer_hears_the_video_on_air.
- **detail (4)**: private state or cosmetic strings.
  - test_analyzer.py::test_legacy_layout_bins_match_the_reference_rounding asserts private `_wlo/_whi/_w`.
  - test_analyzer_words.py: `test_the_analyzer_node_counts_its_bands` (an exact summary string), `test_no_param_of_the_analyzer_is_called_band_alone` (label choice), and `test_the_tuning_node_still_opens_its_section` (navigation wiring).
- **insolvent (1)**: test_analyzer_words.py::test_the_registry_keeps_its_docstring asserts docstring text.
- **history (1)**: test_audio_mix.py::test_the_mixer_without_a_listener_is_v2_unchanged is a plan-45 regression guard that every mixer test already implies.

The challenge overturned two cuts. It kept test_golden_coarse_agreement and test_dynamics_spread_matches_reference, which the reader had cut as duplicates of the bit-exact test, because they are the only tests independent of the shared constants. They are now the two cases of one parametrized test.
