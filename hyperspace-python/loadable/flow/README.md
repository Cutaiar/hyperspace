# The flow-obstacle demos

Two loadable patches that put you in a flow. They are not part of the app;
copy them into the library's `loadable/flow/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py flow
```

The camera is cut into you and what is behind you (`segment`, person mode).
The background goes through a Mosh, dragged along a vector field that is
the sum of the camera's motion and two of the force patches, each a folded group (`force gravity`, `force well`; open one on GRAPH to change it):

- **Flow** of the camera, so your own motion stirs the background;
- **force-gravity**: Line → Scale → Accumulate, a push that builds up (Keep
  0.98: a top speed about 50 times the push);
- **force-well**: a pull toward a Point, strongest at the Point and gone
  0.4 frame heights out.

The sum is then multiplied by 1 − your matte (the `obstacle` group: `segment.1.mask` → To field →
Scale × −1, + 1 → Combine multiply), so **the push stops where you stand**: the
background pools and wakes round you, and you are laid over the result
untouched (`segment.1.fg` on the Composite's over). The Segment's `feather`
(10 px) is how soft that edge of the field is.

The two patches differ in what moves the well's Point (`point.1.x`,
`point.1.y`, −1 … +1 across and up the frame):

| Patch | The Point | Picture | Needs |
| --- | --- | --- | --- |
| `flow-obstacle` | where you leave it | the FaceTime camera (`camera:FaceTime HD Camera`) | nothing |
| `flow-obstacle-skeleton` | follows your right wrist | the Kinect v2's colour | a `kinect2` device and a `joints` device |

On another Mac, or with a USB webcam, pick the camera on channel A's menu
(MEDIA) before anything else: the id in the file is this Mac's.

## The skeleton

A `joints` device (`hyperspace/jointfeed.py`) reads the body of a depth
sensor and feeds each joint's x and y as 0–1 lanes under its role. Add an
entry to the devices list (`devices.json`) beside the Kinect's own, which is
found by itself as `room2` (or whatever role it has):

```json
{ "role": "people", "kind": "joints", "device": "room2", "source": "people",
  "joints": ["r_wrist"], "centre": [0.0, 0.0], "reach": 1.0 }
```

`device` is the Kinect's role; `source` is the pose model's first person
(`people`) or the fitted body (`fit`); `centre` is the metres in the cloud's
frame that read 0.5 and `reach` the metres to either end of the lane.

The patch routesThe patch routes `people:room2/first/r_wrist.x` and `.y` onto `point.1.x` and
`point.1.y` by position. The lanes are in the cloud's frame, in metres about
`centre`: if the Point lands off your hand, move `centre` (its y is the height
of the sensor's optical axis, not the floor) and shrink or grow `reach`. Turn
a route's value negative on GRAPH to flip an axis. The Kinect 360 finds no
people; with `source = "fit"` the `joints` device reads its fitted body
instead.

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
