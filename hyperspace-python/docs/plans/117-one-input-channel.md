# Plan 117: one input channel

A design, not built. 2026-12-29.

## Asked for

> All peripherals need to be routed through the command interface as well. We
> can't rely on all the controllers and stuff like that being connected to the
> engine computer.

> I don't care about patches changing or not. We need to have a unified channel
> that info flows into the engine by. No one-off modularizations.

## Where it stands

Information gets into the engine by many roads: command batches, the ingest
socket, the `keys` message, each device's `poll` / `act` / `feed`, the point
cloud and body accessors, media sources, audio buses, and the render windows'
mouse, keys and file drop. Each new kind of input has made its own.

## The rule

Everything live enters the engine by one channel, `hyperspace.control/1`, and
is taken in at one place. Whatever reads hardware is a **source**: a client of
that channel, in a process of its own, on this Mac or later another.

A source says only these things:

| Message | For | Delivery |
|---|---|---|
| `declare` | the ports it has, each with a name and a type: value, trigger, picture, depth, skeleton, audio | in order |
| values | knobs, sticks, joints, a tempo | newest wins |
| events | buttons, notes, keys, triggers | in order, none dropped |
| frames | pictures, depth, audio blocks | the header on the channel, the bytes through shared memory; pictures newest wins, audio in order |
| commands | a change asked for outright, as the panel does | as today's batches |
| gone | the source left | everything it held is let go |

The engine answers on the same channel with what a source subscribes to:
values for lights, rumble, a sensor's settings, the crop.

There is **no message, type of port or engine-side class for one device**. A
Kinect is a source with depth, picture and skeleton ports. A MIDI desk is a
source with values and events. A new device needs a source and no engine code,
unless it brings a new port type.

## In the engine

- One intake, run once a frame, is the only way in (audio is handed to the
  analyzer as it arrives, not once a frame).
- Every port is a signal named `<source>/<port>`. Routes, rows, graph nodes
  and Learn name signals and nothing else.
- An event a row maps becomes a command, landed by `Surface.land`.
- Mapping, soft pickup, layers and Learn stay in the engine.

## What goes

The `Device` protocol's frame slots and every adapter behind them, the ingest
socket and its `control:` lanes, the `keys` message, `cloud:`, the body and
people accessors, and detection in the engine. Old signal names go too: saved
routes are not carried over.

## The one limit

The engine owns its output windows, so only it can read their mouse, keys and
file drops. It sends them into the intake as a source would. They use the
channel, but the engine process does read them.

## Stages

Each stage moves inputs onto the channel and deletes their old road.

1. The channel and the intake, with MIDI desks on it.
2. Pads, hands, OSC, the DAW bridge, keys and the output windows' input.
3. Kinects, then cameras, NDI and Syphon.
4. Audio and Link. Then the old roads are gone, and a wall test refuses any
   other way in.
5. A source on another computer: pairing, encryption, bandwidth.

## To check

- `tools/bench.py --ref main` at every stage; `tools/bench_hw.py` on the show
  Mac from stage 3.
- Audio through another process is the delay most at risk. Measure it before
  stage 4 moves it.
