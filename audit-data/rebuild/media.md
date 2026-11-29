# media: the rebuilt suite

**Before:** 318 test functions (332 cases) in 17 files, laid out the way plans added them
(`test_media_core`, `test_media_varispeed`, `test_media_loadable`, `test_ndi_loop`, `test_meta_line`...).
Verdicts: 269 keep, 12 rewrite, 37 cut (2 were overturned to cut and 4 to keep on challenge).

**After:** 231 tests in 23 files under `tests/media/`, one file per topic of the spec.
That is 176 moved as-is, 40 merges of 2 or 3 kept tests each, 12 rewrites and 3 new tests.
Tiers: 191 fast, 35 slow (GPU frames or over a second), 5 live (real NDI/Syphon loopbacks).

## Layout

```
tests/media/
  test_opening_sources.py              5   media.1, 5      any id becomes a source; failures are black with a reason
  test_bins_in_the_patch.py            6   media.3, 44     eight channels x sixteen; the bins saved and loaded
  test_slot_switching.py               5   media.4         a slot move opens off-thread, closes on the closer
  test_files_coming_and_going.py       3   media.2, 6, 7   downloading / arrived / replaced / gone; the missing banner
  test_transport.py                   11   media.8-10      rate, loops, pos latch, jog, velocity, freeze
  test_decks_share_sources.py          5   media.11, 12    read once a frame; only the deck on air is heard
  test_frames_and_workers.py           5   media.14-16     MediaFrame, to_rgba, fit_within, Latest, thumb worker
  test_closing_and_exit.py            15   media.13, 19    bounded exit; video picture+sound threads close
  test_stills.py                       5   media.17        decoded once on the pool, capped, HEIC, errors
  test_video.py                        7   media.18, 20    decode to the wanted frame; the scrub proxy
  test_soundtrack.py                  16   media.21        lazy read, decode in video time, bounded window
  test_play_audio_toggle.py           11   media.22        enable/disable on the closer, gain, voices
  test_mixer_stream.py                 4   media.23        one stream: late open, off-thread, retried
  test_mixer_callback.py               9   media.24, 27    never blocks/raises, sums, clips, no alloc, ring
  test_sound_follows_the_transport.py 23   media.25        slaved head: in order, slew, cut, hold
  test_sound_without_clicks.py        10   media.26        fades at voices, windows, seams, track ends
  test_media_folder.py                17   media.28-30     scan, cloud placeholders, twins, adding, thumbnails
  test_live_feeds.py                  18   media.31-36     holders, hold-then-lost, discovery, NDI/Syphon/camera
  test_graph_canvas.py                11   media.37        panel:graph as a GPU frame source
  test_textures_and_fit.py            17   media.38-40, 44 upload only when read and moved; wrappers; fit; previews
  test_channels_in_the_graph.py        9   media.38, 44    wire ends, faces pattern, effect aux inputs
  test_publishing.py                  17   media.41, 42    Syphon/NDI out; NDI on/off from the panel
  test_hot_reload.py                   2   media.45        reload keeps the stream; old state gets new fields
```

## What changed in shape

- **Same outcome, one test.** Where kept tests set up the same thing to look at one outcome they
  became one, often parametrized: the three `want`-lands-on-the-frame decodes; the three
  soundtrack-in-video-time cases; four failed/empty decode retries; the "no twin" trio; the
  mixer-side and varispeed-side copies of "rate 0 / jog coast / once parked is silent" (the
  mixer file and the varispeed file each had one).
- **Sound split by what you hear.** `test_media_mixer` and `test_media_varispeed` mixed stream
  lifecycle, toggle logic, callback safety, head slaving and fades; they now sit in five files
  (toggle, stream, callback, follows-the-transport, without-clicks).
- **Exit in one place.** Close and budget tests from channels, core, folder, mixer, audio and
  video are together in `test_closing_and_exit.py`.
- **Faces/aux tests** (`test_media_faces_aux.py`) were read against outcomes the spec lacks
  (`new.1`, `new.2`: a channel wired into the faces pattern or an effect's aux is what draws).
  They are placed under media.38 for now in `test_channels_in_the_graph.py`. **The spec should
  gain that outcome** (the readers' `spec_missing` gives the wording), as well as "media.a-h are
  wire sources, no ninth, nothing wires into one" (placed under media.44).

## New tests

- `test_opening_sources.py::test_a_source_that_raises_while_stepped_or_frozen_is_an_error_and_the_others_go_on`
  (media.5, sev 3): only the raises-on-open half of the outcome was proven.
- `test_decks_share_sources.py::test_a_source_is_read_once_a_frame_however_many_ask` (media.11):
  begin_frame/read sharing was only seen through the GL fit pass.
- `test_decks_share_sources.py::test_drop_sources_hands_every_source_to_the_closer_and_opens_none_again`
  (media.12): no kept test calls `drop_sources`.

## Gaps

- **media.43** (sev 1, heavy libraries imported only where used): no media test proves it; the
  spec itself points at `tests/test_app_boundary.py`, which belongs to another part. Left there.

## Rewrites (12)

Each drops an internal check and keeps the outcome: `test_shape` (no per-knob defaults),
`test_to_rgba_float` (check the values and alpha, not just dtype), the thumbnail worker (behaviour,
not thread name), `test_read_into_the_readers_own_buffer` (equal samples, not `.base`),
`test_channel_params_registered` / `test_the_sound_params_per_channel` (params drive the channel;
no counts, retired ids, taper strings), `test_a_media_loadable_and_one_without_are_both_six` (no
schema literal), the panel shared-source race (no subclass checks), the frozen rectangle frame
(through MediaState, not a hand-set `_Slot.key`), `test_old_effects_still_compile` (draw equality,
no shader-header text), the publish-only offscreen draw (no GLFW call order), two-decks (no
`MediaState` alias).

## Cuts (37), by reason

- **detail (23)**: pins internals the spec excludes. `test_pool_threads_are_named` (thread
  names), `test_error_text_is_bounded` (error wording), `test_the_transport_is_the_one_clock`
  (private `_want` fields), `test_no_backdrop_graph_unchanged` and three more pinning the built
  graph's node identities, `test_an_underflow_is_counted` (SYSTEM line wording).
- **duplicate (8)**: `test_native_rate_advances` (same path as rate 2),
  `test_a_fetching_file_opens_as_black_fetching`, `test_dataless_flag_is_fetching`,
  `test_rapid_switching_with_slow_closes_stays_fast_and_balances`,
  `test_the_callback_reads_into_its_own_buffers`.
- **history (4 functions, 5 cases)**: retired schemas and params: `test_v2_and_v4_both_load`,
  `test_bmp_file_dropped_with_note`, `test_bmp_alpha_is_an_alias_of_media_alpha`,
  `test_loadable_without_media_keeps_every_value_in_six`.
- **insolvent (1)**: `test_the_app_builds_the_source_on_the_canvas_tap` asserts substrings of
  `app.py`'s source, passing with the code unrun.
- **dead (1)**: `tests/test_live_lock.py::test_the_wait_for_the_lock_is_not_timed` tests a
  harness that lives only under tests/.
