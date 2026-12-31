# Plan 117: one input channel

**Status: decided, not built.** 2026-12-29. [Plan 118](118-input-channel-abstraction.md)
is how the channel is made, and wins where the two differ: its test of the rule
comes first, not last.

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

## The transport, measured

`tools/transport_bench.py`: two 640 × 480 pictures at 30 Hz (depth, colour),
18 channels of audio in 128-frame blocks and 100 events a second, to a
consumer running a 60 Hz loop. One ten-second run a case, a 4-core Linux VM,
zenoh 1.10.2, iceoryx2 0.11.0. p99 delay in ms, events unless said. The same case
moved by 1 to 2 ms from run to run, so nothing here rests on a gap that small.

| One machine | idle | 8 ms of Python a frame | taken once a frame |
|---|---|---|---|
| ZeroMQ, a socket a stream | 0.7 | 8.4 | 16.6 |
| ZeroMQ + shared pictures | 0.6 | 6.1 | 16.1 |
| Zenoh + shared memory | 0.9 | 6.6 | 24.2 |
| iceoryx2 | 0.3 | 8.1 | 14.9 |

| TCP on loopback, shaped | 1 Gbit | 300 Mbit (less than the pictures need) |
|---|---|---|
| ZeroMQ, a socket a stream | 8.7 | 32 |
| ZeroMQ, one socket | 11.5 | 502 |
| Zenoh, its priorities | 10.8 | 98 |

- **Under a busy engine the limit is Python's interpreter lock, not the
  transport.** With a 0.5 ms switch interval in place of 5, the same p99s are
  1 to 4 ms. Receiving must happen outside the lock.
- **One socket is wrong.** On a full link it holds events behind pictures.
- **Zenoh did not earn its place.** Its priorities, untuned, held events back
  three times longer than separate ZeroMQ sockets on a full link, and its
  Python shared memory takes and gives `bytes`, so it copies.
- **iceoryx2 is the fastest on one machine**, by less than the lock costs, and
  has no network.
- **A shared link costs events about 10 ms** even at 1 Gbit, behind a picture
  already on the wire. Smaller pictures (compression, pieces) would cut it.

So: keep ZeroMQ, a socket for each delivery class, pictures through shared
memory on one machine, and receive off the frame loop, outside the lock.

Not measured: macOS, two real machines, a receiver outside the lock, the real
engine's frame (GL calls release the lock, so this load is a hard case),
compression, clock agreement between machines.

## The one limit

The engine owns its output windows, so only it can read their mouse, keys and
file drops. It sends them into the intake as a source would. They use the
channel, but the engine process does read them.

## Stages

Each stage moves inputs onto the channel and deletes their old road.

1. The channel and the intake, with MIDI desks on it.
2. Pads, hands, OSC, the DAW bridge, keys and the output windows' input.
3. Kinects, then cameras, NDI and Syphon.
4. Audio and Link. Then the old roads are gone, and the rule's test has no
   exceptions left but the output windows.
5. A source on another computer: pairing, encryption, bandwidth.

## To check

- `tools/bench.py --ref main` at every stage; `tools/bench_hw.py` on the show
  Mac from stage 3.
- Audio through another process is the delay most at risk. Measure it before
  stage 4 moves it.
