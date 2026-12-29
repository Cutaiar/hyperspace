# Plan 117: the Kinect as a module

A design, not built. 2026-12-29.

## Asked for

> All peripherals need to be routed through the command interface as well. We
> can't rely on all the controllers and stuff like that being connected to the
> engine computer.

For the Kinect the owner set the goal as having it "semantically represented
and routed just like everything else in the program", as a standalone module,
on the same Mac first. Running it on another computer comes later.

## Where it stands

`KinectDevice` and `Kinect2Device` run inside the engine. The engine process
opens the sensor, reads it on a thread and hands the frames around.

| Already through the command interface | Not |
|---|---|
| `request`, `place`, `fit`, `people` (`surface/kinects.py`) | the point cloud (`DeviceRegistry.clouds`) |
| the crop (the graph verb `crop`) | the pictures (`media_sources`) |
| the pane's reads | body and people (`DeviceRegistry.body` / `people`) |
| | the joint lanes (`sources.feed("people", …)`) |
| | sink rows driving infrared and exposure (`send`) |
| | detection (`detected.py`, the USB scan) |

## The shape

A **module** is a process that owns the hardware and is a client of the
engine. It says hello, announces what it has, sends what it reads and takes
what it is asked. The engine never imports libfreenect or libfreenect2.

On the engine's side a `module` device kind stands in for each announced
sensor, under the same role, and offers what `KinectDevice` offers now:
`cloud`, `media_sources`, `body`, `people`, `telemetry`, `options`,
`check_request`, `request`, `place`, `set_crop`. The graph, the panes, the
verbs, the roles and every saved patch stay as they are.

| Engine to module | Module to engine |
|---|---|
| requests, `place`, `fit` and `people` settings | the announcement: role, kind, what it offers |
| the on-air crop quads | telemetry |
| what is wanted: pictures held, body, people, the pane looking | depth and its view (focal, centre, mirror, step) |
| values for the sensor's sink channels | colour, infrared and people pictures, while held |
| | body joints, people, joint lanes |

- **Depth, not points.** The module sends the cropped depth picture and its
  view, and the engine's stand-in builds the cloud (`kinect.deproject`) on a
  thread of its own. Depth is the smallest thing that holds the cloud, so the
  same message serves a network.
- **The body fit and the people finder move with the sensor.** Both already
  run beside it.
- **Messages** travel on the control server, under a new `module` role that
  may send its own sensors' data and receive what is meant for them, and no
  batch or read. Pictures go through shared memory, newest wins.
- **Joint lanes keep their names** (`people:first/r_wrist.x`), so routes hold.
  Ingest cannot carry that today: its names have no `.` or `/`, its scheme is
  `control`, and it takes 32 lanes a client. It gains lanes under a scheme the
  module declares.
- **Detection moves into the module**, which finds its own sensors. The engine
  starts and watches the module on its Mac, as it does the panel.
- **A module gone is a sensor unplugged**: no cloud, black pictures, lanes let
  go.
- **Recorded clouds** (`kind = "cloud"`) are files and stay in the engine.

## Stages

1. **The boundary, in one process.** The messages above as types, the sensor
   code behind them, the stand-in in front, joined by a queue. No behaviour
   changes. A wall test: nothing in the engine reaches the sensor side but
   through the messages.
2. **Two processes on one Mac.** The role, the shared memory, supervision,
   detection in the module. The wall test then forbids the import.
3. **Another computer**, not part of this plan: depth over the network,
   pairing, losslessness and bandwidth.

## To check

- `tools/bench_hw.py --ref main` and a new case for a Kinect frame's cost and
  delay, both on the show Mac.
- Both sensors by hand: hot plug, the v2's four-second close, Vision in the
  module's process.
- Expected, unmeasured: up to one frame more delay, and one more process's
  memory.

## Open

The same module contract fits MIDI and pads. Building it first with a MIDI
desk would prove it on small messages before the Kinect's pictures.

`DECISIONS.md` changes when stage 2 is built: the Kinect's threads and
detection move out of the engine. "Control is on one machine for now" holds
until stage 3.
