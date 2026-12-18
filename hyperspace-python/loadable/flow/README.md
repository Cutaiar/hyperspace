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
| `flow-obstacle-skeleton` | follows your right wrist | the Kinect v2's colour | a Kinect v2 with `lanes` on |

On another Mac, or with a USB webcam, pick the camera on channel A's menu
(MEDIA) before anything else: the id in the file is this Mac's.

## The skeleton

A detected Kinect v2 (`kinect-one`) publishes the first person's joints as
route lanes (`hyperspace/jointfeed.py`), 0–1 each: `people:first/r_wrist.x`
and `.y`, and the same for every joint. It is a setting of this Mac's device,
off until you turn it on, because it keeps the pose model running. In
`~/Hyperspace/machine.json` (app closed), under `devices`:

```json
"devices": { "kinect-one": { "lanes": true, "lanes_x": 0.0, "lanes_y": 0.0, "lanes_reach": 1.0 } }
```

`lanes_x` and `lanes_y` are the metres in the cloud's frame that read 0.5 and
`lanes_reach` the metres to either end of a lane. The patch routes
`people:first/r_wrist.x` and `.y` onto `point.1.x` and `point.1.y` by position.
If the Point lands off your hand, move `lanes_y` (the sensor's optical axis is
its zero, not the floor) and shrink `lanes_reach` for more travel; turn a
route's value negative on GRAPH to flip an axis. A body the pose model is under
15% sure of is not read: it finds false people. The Kinect 360 finds no people.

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
