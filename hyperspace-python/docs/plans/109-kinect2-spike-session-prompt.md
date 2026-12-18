# Plan 109: the opening prompt for the Kinect v2 spike session

Paste everything below the line into a fresh Claude Code session opened in the
Hyperspace checkout on the Mac the Kinect v2 is plugged into. That session runs
the spike in [`109-kinect2-spike.md`](109-kinect2-spike.md) with the owner at
the sensor.

---

You are running the **Kinect v2 proving spike** on this Mac, with the owner
beside the sensor. The plan is `hyperspace-python/docs/plans/109-kinect2-spike.md`:
read it first, all of it. It lists fifteen assumptions the integration was built
on, the probe step that checks each one, and what each answer decides. Your job
is to answer every row with evidence from this machine, fix what is cheap to fix
in the build and the shim, and write down the rest.

The code is already written. Do not redesign it. A finding that needs a design
change goes in the plan's "What the sensor said" section as a recommendation,
for the owner to rule on.

## Before anything

1. `git fetch origin && git switch claude/blissful-meitner-gzwood`, or `main` if
   that branch has merged. Then make your own branch from it for the findings.
2. Read the root `CLAUDE.md`, then `hyperspace-python/docs/plans/109-kinect2-spike.md`,
   `hyperspace-python/hyperspace/kinect2.py` (its docstring), and
   `hyperspace-python/vendor/freenect2-shim/hs_freenect2.h`.
3. Ask the owner, in one message:
   - Is the sensor on its **Kinect Adapter for Windows**, the adapter's power
     plugged in, and its USB cable in a port **on the Mac itself** (not a hub)?
     Which port?
   - Is Hyperspace closed?
   - Is the 360 Kinect here as well (for the `with360` step)?
   - Do they have a tape measure and a flat, empty stretch of wall?

## The steps

Run everything from `hyperspace-python/`. After each step, tell the owner in
one or two lines what it found. Keep every output file.

1. **Build.** `tools/build_freenect2.sh`. If it fails, fix the script (a flag,
   a Homebrew path, the pin) and run it again; record each fix. If OpenCL or
   OpenGL will not build, run it again with `--no-opencl` or `--no-opengl` and
   record that.
2. **libfreenect2's own viewer.** `vendor/freenect2-shim/out/bin/Protonect`
   (then `Protonect cl`, `Protonect gl`, `Protonect cpu`). Ask the owner whether
   the four pictures move smoothly. Note any `[Error]` lines.
3. **The unattended steps.** `uv run python tools/kinect2_probe.py --out kinect2-spike all`.
   It takes a few minutes, and each pipeline case runs in its own process, so
   a crash is a finding, not the end. Ask the owner to keep the scene still
   while `noise` runs.
4. **Mirror.** Ask the owner to stand about 2 m in front of the sensor, facing
   it, with their **right** arm straight out to the side. Then run
   `… snap --label mirror`. Open `kinect2-spike/mirror-libfreenect2-depth.png`
   and `kinect2-spike/mirror-app-depth.png` with the Read tool. In the app's
   picture the raised arm must be on the picture's **left**, as a camera sees
   it. If it is on the right, `kinect2spec.FLIPPED` is wrong.
5. **Wall.** Ask the owner to point the sensor square at a flat wall and
   measure from the sensor's front face to the wall. Run `… snap --label wall`
   and compare `centre_median_m` with the tape.
6. **LED.** Run `… led` and ask the owner what the light did in order (it
   sends off, on, blink, on).
7. **Unplug.** Run `… unplug`. When it says so, ask the owner to pull the
   USB cable. Then plug it back in.
8. **Both Kinects.** If the 360 is here, plug it in too (its own power) and run
   `… with360`.
9. **A take for the body fit.** Ask the owner to walk in, turn around, raise
   both arms and crouch, within 3.5 m. Run `… record --label take --seconds 30`.
   Then run `uv run python tools/body_replay.py kinect2-spike/take.npz` (read
   its `--help` first) and say whether it holds the person.
10. **In the app.** Add to the device list in `config.toml`:

    ```toml
    [[devices]]
    role = "room2"
    kind = "kinect2"
    ```

    Launch Hyperspace. With the owner, check that the SYSTEM page shows
    `room2` connected; that GRAPH shows a **Kinect v2** device node and that
    selecting it opens its pane (radar, video, colour exposure, LED, streams,
    placement, crop, telemetry); that a cloud node set to `room2` draws the
    person; that a crop quad hides what is behind it; that *fit a body* finds
    them; that MEDIA lists `kinect2:room2/depth` (and `/color` or `/ir` once
    chosen in the pane). Switch the video to colour and back, press
    **restart**, then **reconnect**, and check that it comes back each time.
11. `… summary`, which writes `kinect2-spike/findings.json`.

## Fixing what is cheap

You may change, in this session:

- `tools/build_freenect2.sh`, to make it build;
- `vendor/freenect2-shim/hs_freenect2.cpp`, for a call that behaves other than
  its header says (keep the header's contract, or change both and
  `kinect2.ABI`);
- the constants in `hyperspace/kinect2spec.py` the spike measures (`FLIPPED`,
  `IR_WHITE`, `FOCAL`, the exposure and gain bounds);
- "auto"'s order of pipelines in the shim, if OpenGL crashes off the main thread.

Run `uv run pytest -q tests/devices/test_kinect2.py tests/devices/test_kinect2_probe.py tests/panel/test_kinect2_pane.py`
after each change. Anything bigger is a recommendation, not a change.

## Writing it down

- Fill in "What the sensor said" in `109-kinect2-spike.md`. Go row by row
  through the assumptions table, then name the row of the "What each answer
  decides" table each finding lands on, as plan 105's write-up does. Put the
  numbers in a table (fps, gaps, CPU per pipeline and thread).
- Copy the evidence into `hyperspace-python/docs/plans/assets/109-kinect2/`:
  every `*.json` and the `mirror-*` and `wall-*` pictures. Do not commit the
  `.npz` take (it is tens of megabytes). Say where it is kept.
- A finding that a later session needs (a pipeline that must not be used, a
  port that does not work, a constant's measured value) goes into
  `docs/DECISIONS.md` or `docs/DEBT.md`, and the setup steps that worked go
  into `docs/SETUP.md` ("The Kinect v2"). Never into code comments.
- Run `python3 tools/prose_audit.py check` and the fast tests. Commit and push
  your branch, and tell the owner what was found, what was fixed, and what
  needs their ruling.
