# The flow-obstacle demos

Three loadable patches that put you in a flow. They are not part of the app;
copy them into the library's `loadable/flow/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py flow
```

The camera is cut into you and what is behind you (`segment`, person mode).
The background goes through a Mosh, dragged along a vector field that is
the sum of three of the force patches' parts:

- **Flow** of the camera, so your own motion stirs the background;
- **force-gravity**: Line → Scale → Accumulate, a push that builds up (Keep
  0.98: a top speed about 50 times the push);
- **force-well**: a pull toward a Point, strongest at the Point and gone
  0.4 frame heights out.

The sum is then multiplied by 1 − your matte (`segment.1.mask` → To field →
Scale × −1, + 1 → Combine multiply), so **the push stops where you stand**: the
background pools and wakes round you, and you are laid over the result
untouched (`segment.1.fg` on the Composite's over). The Segment's `feather`
(10 px) is how soft that edge of the field is.

The three patches differ in what moves the well's Point (`point.1.x`,
`point.1.y`, −1 … +1 across and up the frame):

| Patch | The Point | Picture | Needs |
| --- | --- | --- | --- |
| `flow-obstacle` | where you leave it | the FaceTime camera (`camera:FaceTime HD Camera`) | nothing |
| `flow-obstacle-skeleton` | follows your right wrist | the Kinect v2's colour | a `kinect2` device and a `joints` device |
| `flow-obstacle-vive` | follows the right Vive controller | the FaceTime camera | an `osc` device and `tools/vive_osc.py` on a SteamVR machine |

On another Mac, or with a USB webcam, pick the camera on channel A's menu
(MEDIA) before anything else: the id in the file is this Mac's.

## The skeleton

A `joints` device (`hyperspace/jointfeed.py`) reads the body of a depth
sensor and feeds each joint's x and y as 0–1 lanes under its role. In
`~/Hyperspace/config.toml`, beside the Kinect's own entry:

```toml
[[devices]]
role = "skel"
kind = "joints"
device = "room2"          # the kinect2 entry's role
source = "people"         # the pose model's first person; "fit" is the fitted body
joints = ["r_wrist"]
centre = [0.0, 0.0]       # metres in the cloud's frame that read 0.5
reach = 1.0               # metres to either end of the lane
```

The patch routes `skel:r_wrist.x` and `skel:r_wrist.y` onto `point.1.x` and
`point.1.y` by position. The lanes are in the cloud's frame, in metres about
`centre`: if the Point lands off your hand, move `centre` (its y is the height
of the sensor's optical axis, not the floor) and shrink or grow `reach`. Turn
a route's value negative on GRAPH to flip an axis. The Kinect 360 finds no
people; with `source = "fit"` the `joints` device reads its fitted body
instead.

## The Vive

A Mac has no SteamVR to track a Vive, so the machine that does runs the
sender, which streams each controller's place as OSC (`tools/vive_osc.py`
has the flags; the `osc` entry to paste here is below):

```toml
[[devices]]
role = "vive"
kind = "osc"
port = 9000
range = [-1.0, 1.0]
rest = 0.5
axes = ["/left/x", "/left/y", "/left/z", "/left/trigger",
        "/right/x", "/right/y", "/right/z", "/right/trigger"]
```

The patch routes `vive:right/x` and `vive:right/y` onto the Point by
position. `--centre` and `--reach` on the sender set where in the room the
frame's middle and edges are. None of this has been run against a real
Vive: the maths and the message addresses are tested, the tracking is not.

## Turn it

| Knob | What it does |
| --- | --- |
| `scale.1.mul` | the fall's push (gravity); `line.1.angle` turns its direction (4.712 down, 0 right) |
| `accumulate.1.keep` | 1 builds up for ever; lower settles at a top speed |
| `scale.3.mul` | the well's strength: below 0 pulls in, above 0 pushes out |
| `scale.2.mul` | the well's reach (−1 / reach) |
| `flow.1.gain` | how hard your motion stirs the background (0: not at all) |
| `mosh.1.refresh` | how fast the clean background comes back |
| `segment.1.feather` | how soft the field's edge at your outline is |
