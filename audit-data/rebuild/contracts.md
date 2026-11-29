# contracts: rebuilt test layout

**Before:** 238 test functions in 52 files. 34 of those files hold only cut tests. They are strays from other topics that run no line of `hyperspace/`, so the audit filed them here. Verdicts: 152 keep, 6 rewrite, 80 cut. Challenges overturned 8: 5 keeps became cuts and 3 cuts became keeps.

**After:** 91 tests in 13 files under `tests/contracts/`:
- 44 moved as they are
- 35 merges
- 6 rewrites
- 6 new

All 158 surviving tests are placed, each exactly once. 80 tests are in the fast tier. 10 are slow: inner pytest runs, real child processes, the real app, and the real pyright run. 1 is live: the real app's hot reload, which opens windows.

```
tests/contracts/
  test_isolation.py               4  own home, no real MIDI/joysticks,      contracts.1, .2, .3, .6
                                     hang fails alone, ctx per test (ALL NEW)
  test_gl_probe.py                5  capped glfw child, skip reasons,       contracts.5
                                     once per worker (1 slow)
  test_live_lock.py               9  flock turns, bounds by holder,         contracts.4
                                     unopenable = skip, wide fixture (4 slow)
  test_tiers_and_shards.py        9  fast/sweep tiers, sweeps.yml paths,    contracts.7, .8, .10, .11
                                     ci_shard split, durations, slow-first
  test_merge_gate.py              3  required check 'tests', shards +       contracts.9, .12
                                     ratchet once, no hands/dream (NEW)
  test_type_ratchet.py           14  what is a complaint, exit 2, how the   contracts.13, .14, .15
                                     baseline moves (1 slow: real pyright)
  test_walls.py                   4  patch/meta wall, SURFACE, import       contracts.20
                                     scanner, stems and splits
  test_doc_tails.py               9  union tails, duplicate/scramble        contracts.18, .19
                                     detectors, sort_register
  test_person_words.py            4  'session' / 'preset' scan, LEFT count  contracts.21
  test_wait_green.py             11  one test per exit code 0-6, read-only  contracts.16, .17
  test_tools.py                  10  tool flags, migrate/copy care, leapc   contracts.24, .25
  test_kept_for_other_parts.py    8  hot reload, quit signals, keyed ramp   (host / media; filed
                                     (1 live, 3 slow)                       under .20, .3, .7)
  test_audit_tool.py              1  suite_audit validate (NEW)             contracts.22
```

## What each file proves

- **test_isolation.py**: all four tests are new, because no kept test proved any of these outcomes. Each test gets its own `HYPERSPACE_HOME`. No test sees a real MIDI port or joystick. A hung test fails alone in both the thread and signal timeout methods. A crashed worker still reports the rest of its tests. The `ctx` fixture is function-scoped everywhere except the two frame modules.
- **test_gl_probe.py**: the probe runs `glfw.init()` in a child with the AppKit args and the 8 s cap, and only once per worker. A child that says no or fails is a skip that carries its stderr. A child that never answers is killed at the cap, even if it ignores SIGTERM.
- **test_live_lock.py**: a real second process waits for the flock. How long a test waits depends on who holds the lock: its own run, another run, no run, or a dead pid of its own run. The wait restarts when the holder changes. A lock file that cannot be opened or locked is a skip. Inner pytest runs prove three things: two workers take turns, a failing live test still frees the lock, and a test on a wider fixture fails by name.
- **test_tiers_and_shards.py**: the default `-m` is the fast tier without sweeps, and every sweep key names a real test. `sweeps.yml` paths equal the sweep files. Each file lands in exactly one shard, the same input gives the same split, and an unnamed file costs the median. Out-of-range shard arguments are refused. JUnit reports become per-file timings, and slow tests are handed out first.
- **test_merge_gate.py**: the job named `tests` needs every job and passes only if all of them succeed. Each shard deselects the ratchet test, which the static job runs once. New: CI's sync works without the hands and dream groups, which takes `UV_NO_GROUP`, the system libraries, `ldconfig` after a cache hit, and no torch or leap import in the fast tier.
- **test_type_ratchet.py**: a new complaint fails when it is over the baseline for its file and rule. That covers a new file, a new rule, one more of a rule, and fixes elsewhere that do not offset it. Moving code within a file is not a complaint, and a missing optional package is not one either. Anything the ratchet cannot judge exits 2. A pyright that times out leaves no process behind. The baseline moves down only on a plain full-sync run. `--check` writes nothing. `--accept` refuses any split where a rule's total rose. `--raise-baseline` is the one way up. CI limits are the baseline moved by `CI_SYNC`.
- **test_walls.py**: every module is on one side of the wall. Patch modules reach meta only through SURFACE. The import scanner reads every shape of import. A stem's splits stay behind its wall, and a missing stem fails by name.
- **test_doc_tails.py**: `.gitattributes` names the four tails. The real docs have no duplicate numbers, no orphan rows or sections, the right cell counts, and every check in a lettered group. The detectors name what a scrambled or doubled merge leaves behind. `sort_register` sorts without changing text, a second run changes nothing, and importing it sorts nothing.
- **test_person_words.py**: 'session' and 'preset' are checked against their allow-lists, and the README is checked too. The allow-list must shrink when a kept use goes. The scanner finds the word in every readable shape.
- **test_wait_green.py**: there is one test per exit code. The newest tests run decides 0 or 2. A moved head is 3, 10 minutes with no run is 4, and 30 minutes still running is 5. No answer from gh is 6, and its stderr is shown. Bad arguments are 1. The waits use a monotonic clock. Two tests check that the tool can only read: every road uses only `pr view` and `run list`, it has one `subprocess.run` with no shell, it imports only the standard library, and it runs on a bare python.
- **test_tools.py**: the maintenance tools read only flags they declare. `migrate_library` has no default path, refuses an ambiguous `--force`, and knows whether the app is open. The README copy refuses a bad library and never overwrites a patch. The leapc build picks the right library and says what is missing.
- **test_kept_for_other_parts.py**: these tests protect real outcomes of other parts' specs. The readers flagged them as `spec_missing` here: hot reload and quit signals belong to host (host.7, host.8), and the narrow keyed ramp belongs to media. They are filed under the nearest contracts outcome so nothing kept is lost. **Move them to `tests/host/` and `tests/media/` when those rebuilds claim them.**
- **test_audit_tool.py**: new. `validate` passes a well-formed audit file and names each way a file can drop, invent or miscite a test.

## Gaps

- **contracts.23** (sev 1): `suite_audit areas` files each test under exactly one part, and `--keep` leaves parts already read as they were. No test exists for this.
- **contracts.26** (sev 1): nothing proves the parity net is frozen. The three `test_golden.py` checks were cut as history because they only check recorded files against themselves.
- **Partly covered:** contracts.11's "prewarm never fails a run" and contracts.20's core/leaf/library walls are not proven by tests filed in this part. The wall tests may live in another part's units.

All severity-3 gaps (contracts.1, .3, .12) have a `new` test, and so does .22. contracts.2 and .6 (sev 2) have one as well.

## Rewrites (6)

- `test_a_file_the_timings_dont_name_counts_as_their_median`: compare the shards as sets of files, not in in-shard order.
- `test_an_index_outside_the_count_is_refused`: my own rewrite, adding the count-under-1 case the spec names.
- `test_ci_is_allowed_the_known_difference…`, `test_ci_has_no_spare_room…`: patch `CI_SYNC` with made-up entries instead of today's dream.py and pinch.py values. Both are merged with the never-negative test.
- `test_the_real_waits_are_the_scripts_and_on_a_monotonic_clock`: drop the poll-interval check, which the spec lists as a not_outcome.
- `test_nothing_in_the_tool_can_merge`: replace the exact import set with "every import is in `sys.stdlib_module_names`". It is merged with the every-gh-call test.
- `test_every_args_attribute_a_tool_reads_is_a_flag_it_declares`: check only the maintenance tools, not the ~99 demo scripts.

## Cuts (80), by reason

- **detail (48)**: these pin constants, wording or internal tables instead of an outcome. Many are strays from other topics.
  - `test_matte_peak::test_key_and_matte_share_one_measure_and_one_ramp` greps shader text.
  - `test_ci_layout::test_the_committed_timings_split_four_ways_within_a_tenth` depends on aging timings and the four-shard count, both not_outcomes.
  - `test_live_lock::test_a_holder_writes_run_and_pid…` pins the lock payload, a not_outcome.
  - `test_type_ratchet::test_the_file_is_one_rule_a_line_and_sorted` pins the baseline JSON layout.
  - `test_doc_numbers::test_a_rows_check_cell_agrees_with_its_section` was overturned by a challenge: the check-cell convention is not in contracts.18.
  - `test_wait_green::test_a_last_sleep_stops_at_the_deadline` was overturned: it pins the poll cadence.
- **dead (11)**: the function or file no longer exists, often because it walked the cut corpus. Examples: `test_faces_map.py` (2), `test_retaper::test_every_corpus_loadable_is_marked…`, and `test_golden_frames::test_renaming_moved_no_golden`.
- **duplicate (11)**: another test proves the same thing more strongly.
  - `test_gl_probe::test_a_probe_that_times_out_names_the_alert_and_the_guide` (overturned) duplicates the real-child timeout test.
  - `test_wait_green::test_a_child_process_exits_with_the_code` (overturned) duplicates the bare-python test.
  - `test_quit_signal::test_sigterm_is_left_to_the_kernel_and_ends_the_real_app` duplicates the wedged-process test.
  - `test_layer_boundary::test_no_module_is_on_two_sides` is implied by every-module-on-the-wall.
- **history (8)**: these are plan exit checks and retired-name checks.
  - The three `test_golden.py` checks of the plan-00 trace files.
  - `test_plan36_edges::test_the_edge_tables_are_gone`.
  - `test_one_mirror::test_a_real_hot_reload_keeps_every_node_on_the_one_mirror`, a state from before plan LY1.
- **insolvent (2)**: these can never fail. `test_person_words::test_rig_is_a_word_again` matches a string with no 'session' in it. `test_what_preset_left_is_still_there` subtracts from an empty counter.
