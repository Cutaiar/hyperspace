# The input channel: what is left to check on a Mac

For the session that packages every outstanding Mac test. Branch `claude/input-channel`.
Nothing here has run on a Mac or with real hardware; the Linux suites pass.

**Not ready to run yet.** Main has since changed how Rekordbox is followed (#943), which
conflicts with this branch. Merge main first. The Rekordbox check is then L211 in
TESTING-GUIDE, not one of these.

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
| 4 | Another app sends Syphon to Hyperspace | Shown as before. Syphon is still read in the engine, so this looks for a regression |
| 5 | Mac otherwise idle: `uv run python tools/bench_hw.py --ref main` | No slower than main. Ask the owner first |

## Built-in or easy to find

| # | Needs | Do | Should happen |
|---|---|---|---|
| 6 | Built-in camera | Put it on a media channel; allow the camera if asked | The picture shows; a refusal is said in words on SYSTEM |
| 7 | A USB camera | Plug it in while the app runs, then pull it out | Listed within a few seconds; gone when pulled, the app carries on |
| 8 | Built-in microphone, an audio interface | Listen to each; unplug the interface and put it back | Bands move; it is heard again when back |
| 9 | A phone with an OSC app | Send a fader and a button to the OSC device | The fader moves its param; the button fires once a press |
| 10 | A DAW or an IAC bus | MIDI into the bridge's `in` | The `ext` lanes move |
| 11 | An NDI sender on the network | Put it on a media channel | The picture shows with its right colours |

## Controllers

| # | Needs | Do | Should happen |
|---|---|---|---|
| 12 | Xbox pad over Bluetooth | Buttons, D-pad, sticks, triggers, with another app in front too | All heard. The likeliest to fail: GLFW reads it in a program with no window |
| 13 | DualSense or Edge, USB and Bluetooth | The same, and touchpad, tilt, light, rumble; allow Input Monitoring if asked | All heard; the light and rumble answer; rumble stops at the quit |
| 14 | Joy-Con | Buttons, stick, `totem.on` and turn it | The shape follows the turn without drift or jumps |
| 15 | Wired Xbox 360 pad (Afterglow) | Buttons and sticks | All heard, its name on SYSTEM |
| 16 | Any pad | Hold a held button and switch the pad off; tap a button as fast as you can | What was held lets go; no tap is lost |
| 17 | APC40 | Knobs, faders, SHIFT, a power cycle with a button held | Lights come back; the held button lets go; idle lights play |
| 18 | Leap, with Ultraleap's service running | Plug in; move both hands; pinch; kill `leapsource` | Listed by itself; hands drive the shape; back after the kill. The "Hyperspace Hands" MIDI port appears |

## Kinects

| # | Needs | Do | Should happen |
|---|---|---|---|
| 19 | Xbox 360 Kinect | Depth and colour; pull the USB cable and put it back | Both pictures; back by itself |
| 20 | Xbox One Kinect | The same, then quit the app and start it again | It closes cleanly (up to 5 s) and opens the second time with its power left in |

## A second computer

| # | Needs | Do | Should happen |
|---|---|---|---|
| 21 | Two Macs on one cable or network, same build | SYSTEM: Pair a computer; type the line it shows on the other; `hyperspace sources run` there | It pairs; the other's controllers are listed beside this one's |
| 22 | As 21, a desk or pad, and a camera or Kinect there | Play a knob while the picture comes across | The knob feels immediate; the picture follows |
| 23 | As 21 | Pull the network, put it back; Forget the computer | Lost, then back by itself; after Forget it is gone |
