# Plan 111: the opening prompt for the infrared depth-cut session

Paste everything below the line into a new Claude Code session on the Mac
with the Kinect v2 (the owner beside it for the takes and the hand check).

---

You are building plan 111: the Kinect v2's infrared cut by its own depth
before Apple Vision looks for people in it, so a busy background (an office
chair, found again and again as a person) stops producing false people.
Read the plan; build what the owner's answers say; measure it on recorded
takes; run the hand check with the owner; open a PR.

## Before anything

1. `git fetch origin`, then work in a worktree of your own on the branch
   `claude/plan-111-ir-depth-cut` (draft PR #813, which holds this plan).
   Merge `origin/main` into it first if `main` has moved.
2. Read the root `CLAUDE.md` and follow it exactly. Then read
   `hyperspace-python/docs/plans/111-ir-depth-cut.md`, all of it, and
   plan 110 (`110-vision-people.md`) §1, §4 and "What the first run of
   check 10 found". Then `hyperspace/people.py` (`Settings`, `lift`,
   `window_depths`), `hyperspace/peopletrack.py` (`PeopleTracker.step_once`,
   `VisionPose`), `hyperspace/kinect2.py` (`_find_people`, `people_picture`,
   `ir_grey`) and `hyperspace/ui_kinect2.py` (`_people`).
3. Ask the owner E1–E6 (plan 111 §4) in one message, each with what it
   means and the recommendation. Build what they answer. If an answer
   needs a schema bump or a migration, stop and say so before building.

## Build

1. **The cut, pure:** `people.cut_picture(picture, depth, near, far,
   kernel, fill)` in `hyperspace/people.py`, numpy only (no scipy, no
   OpenCV: the package has neither). The in-range mask of the depth
   (`near` ≤ z ≤ far, 0 is no reading), eroded by a `kernel` × `kernel`
   square, ANDed with the picture; the rest `fill`. Its knobs on
   `people.Settings`. Tests in `tests/devices/test_people.py`: a person
   in front of a far wall keeps their pixels and loses the wall's; a pixel
   in range but next to an out-of-range one is cut (the kernel); a 0
   reading is outside; the picture is never written in place; a 512 × 424
   cut under 1 ms (a loose bound, marked as the suite marks timing tests).
2. **Applied on the tracker's thread** in `PeopleTracker.step_once`, before
   `model.run`, when the settings say so; `lift` keeps the uncut depth.
   Test with the fake model in `tests/devices/test_people_tracker.py`
   that the model is handed the cut picture and the lift the whole depth.
3. **What the owner chose for E1 (the far), E6 (seeing it)** and the pane:
   the people fold gains the cut's on/off and whatever E1 puts there, in
   the fold's existing style; test them as `test_kinect2_pane.py` tests
   the fold. Keep the panel's walls (`tests/panel/test_import_walls.py`,
   `python3 tools/panel_reach.py check`).
4. **The recorder:** `tools/kinect2_people_take.py` with `record` and
   `replay` as plan 111 §5 says. It opens the sensor itself, so Hyperspace
   must be closed while it records. Replay runs the real `VisionPose`.

## Measure, then the hand check

- Record the takes of plan 111 §5 with the owner. The owner works alone:
  start a recording only after they say they are in place, and check the
  take holds them (draw Vision's joints on a contact sheet of a few frames
  and look) before drawing any conclusion from it.
- Replay each take with the cut off and on, for the kernel and fill
  choices E3/E4 leave open; put the numbers in the plan (a table: take,
  setting, false people, joints per real person, ms).
- Hand check with the owner, the pass line in plan 111 §5.3. Write the
  results into the plan.

## Then

- Update ARCHITECTURE (the `people.py` and `peopletrack.py` rows, the new
  tool), DECISIONS (a row for the cut and the owner's E answers) and DEBT
  as CLAUDE.md asks.
- Run, from `hyperspace-python/`: `uv run ruff check .`,
  `python3 tools/prose_audit.py check`, the fast tier `uv run pytest -q`,
  and the type ratchet `uv run pytest -q -n0 -p no:cacheprovider --all
  tests/contracts/test_type_ratchet.py::test_no_new_complaint_in_the_app`.
  On this Mac the ratchet also flags `hyperspace/pinch.py` (pyobjc's
  stubs), and `test_entries_and_list_changes.py::test_the_list_is_watched…`
  and `test_kinect.py::test_a_colour_picture_is_published_once…` fail
  under load; all three pass on CI's Linux or when run alone.
- Commit, push to #813, mark it ready when the owner says, and get CI green (a PR that
  conflicts with `main` runs no checks: merge `origin/main` in first).
  Do not merge it unless the owner tells you to.
- The worktree has no built `hs_freenect2`: copy
  `vendor/freenect2-shim/out/` from the main checkout
  (`/Users/dallman/antigrav_repos/hyperspace/hyperspace-python/vendor/freenect2-shim/out`)
  into the worktree before running the app or the recorder.
