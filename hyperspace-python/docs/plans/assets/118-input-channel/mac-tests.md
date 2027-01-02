# The input channel: what is left to check on a Mac

For the session that packages every outstanding Mac test. Branch `claude/input-channel`.
Nothing here has run on a Mac or with real hardware; the Linux suites pass.

**Passed on `9a952329a`:** 1, 2, 4, 5 and 7. A source that closes is gone at once. The real app lost no
picture while its Syphon program was killed and started again.

**Left of the must-pass rows:** 6, 3, 8, 9, 11, and those of 15 to 23 whose hardware is at hand. Main is
merged in up to #946 (`de55afd8d`), which is the baseline for the benches.

**Must pass before it merges, in this order:** 1, 2, 4, 5, 6, 7, 3, 8, 9, 11, then those of 15 to 23
whose hardware is at hand and used in a show. **Can follow:** 10, 12 to 14, and 24 to 27 (two Macs).
Stop and report if 1, 4 or 5 fails: the rest lean on them.

**Rekordbox:** L211 in TESTING-GUIDE as it is on this branch (its step 5 differs from main's) is the
only check. Any check of Ableton Link is void.

**Permissions, for whatever starts the app (the terminal):** Accessibility (6), Camera (9, 10),
Microphone (11), Input Monitoring (16), Local Network if macOS asks (12, 14, 24 on).

**What it writes:** `uv sync` and the channel's build, in the checkout; the app's own settings in its
home folder, with the pairing keys and the paired computers in 24 to 27; while linked to Rekordbox, a
copy of its library in `$TMPDIR`, removed after. Nothing of Rekordbox's is written.

## Set-up, once

1. Check out the branch, `uv sync`, then `tools/build_channel.sh` (needs Rust). An engine
   with an old build of the channel serves no panel.
2. Start the app. In its output each input program says `started, pid …`.

## No hardware

| # | Do | Should happen |
|---|---|---|
| 1 | Start, leave it a minute, quit | Every input program starts; none crashes in a loop; after the quit no `hyperspace.*source` process is left |
| 2 | Kill one input program while running (`kill -9 <pid>`) | It is started again within seconds; the picture never stops |
| 3 | In the output window: drag, shift-drag, wheel, ↑ / ↓, B, F, ⌘Z | The shape turns, pans, zooms and rides depth as before; ⌘Z undoes |
| 4 | `uv run pytest -q -n0 -m live tests/media -k "syphon or server"` | All pass, none skipped. The one that matters is `test_a_real_server_is_shown_by_way_of_the_real_program_and_outlives_it`: Syphon now runs in `syphonsource`, and the engine is given only the number of the surface |
| 5 | Show another app's Syphon picture; resize it there; `kill -9 $(pgrep -f syphonsource)`; then quit the sender and start it again | Upright, right colours; the size follows; the kill does not disturb the picture, and SYSTEM says the program was started again; black a second after the quit, back by itself |
| 6 | L211 in TESTING-GUIDE, Rekordbox on this Mac | As it says there. Ableton Link is gone; the reader is a program on the channel (`rekordboxsource`) |
| 7 | GRAPH's canvas on a channel (`panel:graph`) | It shows, with its usual echo. It comes the same way as 5 |
| 8 | Mac otherwise idle: `uv run python tools/bench_hw.py --ref main`, then `tools/bench.py --ref main` | No slower than main. Ask the owner first. The `mandel` case already fails on main there, and the tool can say SLOWER of a tree against itself |

## Syphon out (branch `claude/syphon-out`, its own PR, after the rest has passed)

| # | Do | Should happen |
|---|---|---|
| S1 | `uv run pytest -q -n0 -m live tests/media -k "syphon or server"` | All pass, none skipped, `test_a_real_server_shows_what_the_engine_drew_and_outlives_its_program` among them |
| S2 | Look at the panel: output 1 behind GRAPH, the thumbnails, a wireframe | All there and as smooth as before; the panel reads them over Syphon |
| S3 | Publish output 1 (`hyperspace publish syphon on`) and show it in another app; change the output's size | Upright, right colours, smooth; the size follows. The app is now listed as Hyperspace |
| S4 | `kill -9 $(pgrep -f syphonsink)` with S2 and S3 on | The engine's own picture never stops; the panel's and the other app's come back within a few seconds; SYSTEM says the program was started again |
| S5 | Mac otherwise idle: `uv run python tools/bench_hw.py --ref origin/main` | The `syphon` case is no slower than main |

## Built-in or easy to find

| # | Needs | Do | Should happen |
|---|---|---|---|
| 9 | Built-in camera | Put it on a media channel; allow the camera if asked | The picture shows; a refusal is said in words on SYSTEM |
| 10 | A USB camera | Plug it in while the app runs, then pull it out | Listed within a few seconds; gone when pulled, the app carries on |
| 11 | Built-in microphone, an audio interface | Listen to each; unplug the interface and put it back | Bands move; it is heard again when back |
| 12 | A phone with an OSC app | Send a fader and a button to the OSC device | The fader moves its param; the button fires once a press |
| 13 | A DAW or an IAC bus | MIDI into the bridge's `in` | The `ext` lanes move |
| 14 | An NDI sender on the network | Put it on a media channel | The picture shows with its right colours |

## Controllers

| # | Needs | Do | Should happen |
|---|---|---|---|
| 15 | Xbox pad over Bluetooth | Buttons, D-pad, sticks, triggers, with another app in front too | All heard. The likeliest to fail: GLFW reads it in a program with no window |
| 16 | DualSense or Edge, USB and Bluetooth | The same, and touchpad, tilt, light, rumble; allow Input Monitoring if asked | All heard; the light and rumble answer; rumble stops at the quit |
| 17 | Joy-Con | Buttons, stick, `totem.on` and turn it | The shape follows the turn without drift or jumps |
| 18 | Wired Xbox 360 pad (Afterglow) | Buttons and sticks | All heard, its name on SYSTEM |
| 19 | Any pad | Hold a held button and switch the pad off; tap a button as fast as you can | What was held lets go; no tap is lost |
| 20 | APC40 | Knobs, faders, SHIFT, a power cycle with a button held | Lights come back; the held button lets go; idle lights play |
| 21 | Leap, with Ultraleap's service running | Plug in; move both hands; pinch; kill `leapsource` | Listed by itself; hands drive the shape; back after the kill. The "Hyperspace Hands" MIDI port appears |

## Kinects

| # | Needs | Do | Should happen |
|---|---|---|---|
| 22 | Xbox 360 Kinect | Depth and colour; pull the USB cable and put it back | Both pictures; back by itself |
| 23 | Xbox One Kinect | The same, then quit the app and start it again | It closes cleanly (up to 5 s) and opens the second time with its power left in |

## A second computer

| # | Needs | Do | Should happen |
|---|---|---|---|
| 24 | Two Macs on one cable or network, same build | SYSTEM: Pair a computer; type the line it shows on the other; `hyperspace sources run` there | It pairs; the other's controllers are listed beside this one's |
| 25 | As 24, a desk or pad, and a camera or Kinect there | Play a knob while the picture comes across | The knob feels immediate; the picture follows |
| 26 | As 24 | Pull the network, put it back; Forget the computer | Lost, then back by itself; after Forget it is gone |
| 27 | As 24, a Syphon sender there | Put it on a media channel here | Listed as `syphon:<app>/<server>@<computer>`; shown upright, right colours |
