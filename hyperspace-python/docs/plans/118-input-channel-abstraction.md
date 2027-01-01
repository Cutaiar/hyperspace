# Plan 118: the input channel's abstraction, in Rust over ZeroMQ

**Status: all stages built, but that nothing crops; pictures between machines are always packed. Every input is a source but Syphon and the output windows' own mouse and keys.** 2027-01-01. It fills in plan 117's channel: what a source
and the engine call, what goes on the wire, and what keeps it fast between two
machines.

## Asked for

> rust is the answer for this particular module, as well as zeromq. let's design
> that abstraction such that it will scale to networked machines with as little
> overhead latency/ bw as possible

And, for the whole of plan 117: one unified channel into the engine, no one-off
modules.

## The idea

A source never says how something travels. It declares **ports**, and each
port says what may happen to its data under pressure. The channel does the
rest, the same on one machine and on two. No part of it names a device.

| Merge rule | Under pressure | For |
|---|---|---|
| `last` | a newer value takes the older's place | knobs, sticks, joints, a tempo |
| `sum` | moves add up | relative encoders, a mouse, a wheel |
| `keep` | kept, in order | buttons, notes, commands |
| `newest` | an unsent frame gives way to a newer one | pictures, depth |
| `deadline` | in order; a block past its time is dropped | audio |

`sum` matters: a relative encoder under "newest wins" loses turns. What
travels is the running total, a whole number of steps, and the intake takes the
difference from the last total it had. A lost message then loses nothing, and
one sent twice adds nothing.

## What is called

```rust
// a source, on any machine
let mut src  = Source::connect(engine, Identity { name: "apc40", key })?;
let knob     = src.port("knob/1",  Port::value(1).merge(Last))?;
let jog      = src.port("jog",     Port::value(1).merge(Sum))?;
let pad      = src.port("pad/1",   Port::event())?;
let depth    = src.port("depth",   Port::frame(U16, [480, 640]))?;
let light    = src.port("light/1", Port::value(1).out())?;   // engine → source

src.set(knob, &[0.42]);
src.event(pad, Down(0.8));
if let Some(mut slot) = src.frame(depth) {      // None: nobody wants it now
    sensor.read_into(&mut slot);                // straight into shared memory on one machine
    slot.send(shot_at);
}
for (port, value) in src.received() { /* light it */ }
```

```rust
// the engine: one intake, its own thread
intake.take(&mut frame);        // once a frame: what changed, events in order, newest pictures
intake.audio(port).read(..);    // the analyzer's, as it arrives
intake.want(port, Want { hz: 30, crop });
intake.set(light, &[1.0]);
```

Nothing here blocks. A source on the engine's Mac makes the same calls.

## The parts

One crate, `native/hs_channel`:

| Module | Holds | Knows |
|---|---|---|
| `port` | ports, merge rules, the outbox that coalesces | nothing of the wire |
| `wire` | the messages as bytes | nothing of ZeroMQ |
| `clock` | the offset between a source's clock and the engine's | |
| `link` | the sockets, the windows, shared memory | ZeroMQ, here alone |
| `source`, `intake` | the two ends above | |
| `ffi` | a C interface | Python, here alone |

`ffi` is loaded with ctypes, as `hs_body` and `hs_mandel` are, so there is no new
kind of build. Python makes **one call a frame** and reads the arrays it fills;
no Python runs for a message. The receiving thread never takes the
interpreter's lock.

## The wire

One endpoint and one protocol, with three connections to a source, because
TCP delivers a connection in order and a knob must not wait behind a picture:

| Connection | Carries |
|---|---|
| **signals** | declarations, values, events, commands and replies, lights, wants, clock |
| **frames** | pictures and depth, in pieces |
| **audio** | blocks |

Frames and audio connect only when something wants them.

**Values and events share a connection and an order.** FINE held, then a knob
turned, must arrive that way round. The outbox therefore merges values only
between two events, never across one.

**Names travel once.** `declare` gives each port a 16-bit number. After that a
knob's change is 8 bytes (port, time, value) behind one 16-byte header a
message. With TCP and Ethernet around it that is about 116 bytes: a knob
moving 100 times a second is about 0.1 Mbit/s. Many changes share one header.

**Nothing queues at the sender.** ZeroMQ's queues are kept at a message or so;
what cannot go yet waits in the outbox, where a newer value replaces it. After
a stall the engine gets where the knob is, not where it has been.

**Frames go in 32 KB pieces with a window.** At most 64 KB is unacknowledged, so
at most that much is ever ahead of a knob on the link. A longer round trip
needs a larger window (64 KB over 3 ms is 170 Mbit/s): it grows with the
measured round trip and stops when signals slow down. **The window is the
intake's, one for each network link and shared by every source on it**: windows
per source would add up ahead of a knob.

**Bandwidth is spent only on what is wanted.** The engine asks for a port at a
rate and crop, and the source crops before sending. The two Kinect pictures
used here are 369 Mbit/s raw at 30 Hz. Compression is a property of the port,
chosen when the link is slower than the pictures; lossless for depth. Which
codec is to be measured.

**On one machine pictures go through shared memory** and only their header
travels. ZeroMQ is not zero-copy between processes: `ipc` is a Unix socket, and
the kernel copies in and out. So the source is handed the shared slot to write
into, and the engine reads it where it lies, held until it lets go: the channel
itself copies nothing. A library that only hands over its own buffer costs one
copy. Between machines the same slot is an ordinary buffer. The engine publishes a random number in shared memory, and a source
that can read it back is on the same machine: tried, not configured.

## When the link misbehaves

- **Heartbeats** find a source gone, and what it held is let go: a dropped
  Wi-Fi link never leaves a button stuck.
- **ZeroMQ reconnects by itself, and can lose messages doing it.** So every
  signals message has a number, the intake acknowledges the last it took, and
  the source keeps what is not acknowledged. After a reconnect it sends that
  again, in order, with values between events merged; the intake skips numbers
  it has had. Each event and command lands once. Acknowledgements ride on
  messages going back anyway, or go alone a few times a second.
- **Either end restarting** starts a new epoch: the source declares again and
  sends its state (every value, every total, every button held). The first
  total of an epoch is where counting starts, not a move.
- **A press that arrives late still fires** (the owner's decision), in its place
  in the order and with the time it happened.
- **A command is never lost in silence.** It lands and is answered, or its
  sender is told it did not.
- **Time.** Each change carries when it happened. The clock exchange turns that
  into engine time, so tap tempo and audio do not inherit the network's jitter.

## Who may connect

ZeroMQ's own CURVE encrypts and authenticates. A machine is paired once, by a
code shown on the panel. A paired source may declare ports and feed them;
sending commands is a separate right.

## One channel, not a second one

The panel, the plugin and Telephone speak JSON over ZeroMQ to
`surface/wire/server.py` today. The intake takes over that endpoint first and
hands their messages to Python unread, as `keep` signals. There is never a moment
with two doors. Their JSON can become compact later, or never.

## Measured

A Rust prototype on the `zmq` crate: two network namespaces joined by a shaped
link, a knob at 200 Hz beside two pictures at 30 Hz (369 Mbit/s), 5 s a run,
two runs each. The knob's delay, ms:

| Link | Pictures sent whole, p50 / p99 | In pieces, 64 KB window, p50 / p99 |
|---|---|---|
| 1 Gbit | 0.45 / 6.5–7.2 | 0.35 / 0.6 |
| 400 Mbit | 3.2 / 5.5–6.0 | 0.6 / 1.2 |

Pictures arrived equally fast either way, and a knob alone on the link took
0.4 / 0.5. The prototype polls signals and frames on one thread. The link had
no added round trip and lost nothing.

This is delay to the intake. What a knob changes still shows on the next frame
drawn, up to 16.7 ms later at 60 fps, whatever the channel does.

Plan 115 measured the show Mac: its slow patches are slow at drawing, not at
Python, and a Python thread that never rests is what stalls the engine. So Rust
here is the channel alone, and nothing of it runs Python for a message.

## The crate

`zmq` 0.10.0 bundles and builds libzmq 4.3.4, and exposes the heartbeat, buffer,
queue, CURVE and ROUTER options used here. Two things to know:

- its bundled build leaves CURVE out; it needs libsodium at build time;
- it has no `XPUB_NODROP`, which today's server uses for its fast feeds. Those
  feeds become `last` ports, whose outbox does that job.

## Limits

- **Wi-Fi.** TCP holds everything behind a lost packet until it is sent again.
  Low delay is a promise for a cable only. `link` is one module, so a datagram
  link could stand beside ZeroMQ later without changing a source.
- **Not measured:** macOS, two real machines, round trip and loss, reconnects,
  several sources sharing a window, CURVE's cost, compression, the Python call.

## Order

0. **The rule's test, before any of it.** A contract test finds what writes a
   param, fires a trigger or feeds a lane, and what imports a hardware library.
   It fails on any that is neither the channel nor a named internal of the
   engine (a load, undo, a macro). Today's roads are its list of exceptions,
   which only shrinks; each stage below takes its own off.
1. `port`, `wire`, `clock`, with tests and no network: among them, messages lost,
   repeated and cut off by a restart at every point, with each event landing once
   and each total exact.
2. `link` and `intake`, taking over today's endpoint; the panel works as before.
3. The first source, a MIDI desk: values, sums, events and lights in one device.
4. Frames and shared memory, for the Kinect. Then audio.
5. A second machine: pairing, windows by round trip, compression.

Stages 2 and 3 are plan 117's first stage. The delay with the real engine and on
the show Mac is measured at stage 2, before any device depends on it.
