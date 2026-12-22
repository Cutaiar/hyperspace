# Plan 110: the opening prompt for the Vision people session

Paste everything below the line into a new Claude Code session on the Mac
with the Kinect v2 (the owner beside it for the hand checks).

---

You are finishing plan 110, several people on a Kinect from Apple Vision's 2D
body pose, lifted by the depth. It is built and open as draft PR #809
(branch `claude/vision-people`, base `main`). Your job: apply the owner's
rulings, run the hand checks with the owner, and get #809 green and ready for
the owner to merge. Do not redesign what the rulings do not touch.

## Before anything

1. `git fetch origin`, then work on `claude/vision-people` in a worktree of
   your own. Merge `origin/main` into it first if `main` has moved.
2. Read the root `CLAUDE.md` and follow it exactly. Then read
   `hyperspace-python/docs/plans/110-vision-people.md`, all of it, especially
   §5, "The owner's rulings" and §6's hand checks. Then
   `docs/plans/109-kinect2-spike.md` ("What the sensor said"),
   `hyperspace/people.py`, `hyperspace/peopletrack.py`, `hyperspace/kinect.py`,
   `hyperspace/kinect2.py`, `hyperspace/ui_kinect.py` and `hyperspace/ui_kinect2.py`.
3. Ask the owner D3 and D4 (§5) in one message, if the plan still shows them
   unanswered, with what each means and your recommendation:
   - **D3:** each Kinect has one "body" (what a body mask follows). With
     people tracked, which one is it, and is that choice saved (an entry key
     on the Kinect, kept across launches) or this run's only (as built: a pane
     choice)?
   - **D4:** how the people reach patches: a body mask that names a person (a
     schema bump), a mask of everyone, route sources (count, the nearest
     person's hands…), skeletons drawn in the scene. Which first, and which
     at all.
   Build what the owner answers only if it is small; otherwise write it into
   the plan as the next step.

## The rulings to apply

1. **Panes:** on both Kinect panes, the body fit's section and the people
   section each become a collapsible section, closed by default, placed at
   the very end of the pane's scroll, so opening one moves nothing above it.
   Keep the panel's import walls (`tests/panel/test_import_walls.py`,
   `tools/panel_reach.py check`); test the order and the folding as the
   pane tests do (`tests/panel/test_kinect_pane.py`, `test_kinect2_pane.py`).
2. **Up to six people:** the default stays six.
3. **Standalone sensors:** the 360 and the v2 do not run together for now.
   Share only behaviour truly common to both; where the v2 is better served
   by its own integration code, give it its own. People on the 360 are not a
   goal: keep the 360's people path only if it costs nothing to keep and
   test; otherwise take it out and say so in the PR.
4. **Thresholds:** tuned by hand; no tuning tooling.
5. **Vision only, and a SYSTEM card for its hardware:** show what Vision runs
   on (Neural Engine, GPU or CPU, as the tracker chose it), its cost per frame
   and rate, and, if the Mac exposes it without root, how busy that hardware
   is (look at what IOReport gives an unprivileged process, as tools like
   macmon do; `powermetrics` needs sudo and is out). If utilisation cannot be
   read without root, the card shows what can be, and the plan says why.
   Not urgent: do it after 1–3.

## Then

- Update ARCHITECTURE, DECISIONS and DEBT as CLAUDE.md asks; record what you
  did under the plan's rulings.
- Run, from `hyperspace-python/`: `uv run ruff check .`,
  `python3 tools/prose_audit.py check`, the fast tier `uv run pytest -q`, and
  the type ratchet `uv run pytest -q -n0 -p no:cacheprovider --all
  tests/contracts/test_type_ratchet.py::test_no_new_complaint_in_the_app`.
  On this Mac the ratchet also flags `hyperspace/pinch.py` (pyobjc's stubs)
  and `test_entries_and_list_changes.py::test_the_list_is_watched…` fails
  under load; both happen on a clean `main` here and pass on CI's Linux.
- Run §6's hand checks with the owner, one at a time, and write the results
  into the plan. Ask the owner which ones they want to run today.
- Commit, push, and get CI green on #809. Mark it ready for review when the
  owner says; do not merge it yourself unless the owner tells you to.
