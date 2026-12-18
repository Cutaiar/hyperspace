# The point-cloud test patch

`cloud-test` tries the point cloud as a patch's node, a shape with only
vertices. It is not part of the app; copy it into the library's
`loadable/clouds/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py clouds
```

It names two devices. `kinect-360` is an Xbox 360 Kinect, detected once it is
plugged in. `scan` is a recording, held by this Mac's meta controller as a
recorded cloud: with Hyperspace closed, add it to `meta.clouds` in
`~/Hyperspace/machine.json`:

    "meta": { "clouds": { "scan": { "file": "clouds/knot.npz" } } }

`scan` is the recording the tests use, so no sensor is needed: copy
`tests/fixtures/clouds/knot.npz` to `~/Hyperspace/clouds/knot.npz` (a relative
`file` is the machine home's).

Load `clouds/cloud-test`. What each node is for:

| Node | Device | What to check |
| --- | --- | --- |
| `cloud` | `scan` | Wired into the scene: four copies on a grid, orbiting (Field motion), turned by its own Yaw and Pitch. Its knobs (`cloud.*`) are on its node; change Instances, Layout, Spacing, Pan and Scale and watch only the cloud move, never the shape. |
| `cloud.2` | `kinect-360` | Wired, moved right, white points (Colours off). With no Kinect plugged in its node says "kinect-360 is not on this Mac" and draws nothing. |
| `cloud.3` | none | Not wired, no device: its node says "no device: pick one on its menu". Pick `scan` on its menu (device ▸), then wire it into `scene.geometry`: it draws, on the left. |

Then, on GRAPH: add a fourth from the picker (scene ▸ point cloud) and it is
`cloud.4`, with its own `cloud.4.*` knobs; delete one; cut a cloud's wire into
the scene and that cloud goes from the picture. Save, load again: the same.
Plugging a cloud device in picks nothing by itself.
