# The Kinect demo

`kinect-mirror` shows what the `kinect` device (`hyperspace/kinect.py`) gives
a patch. It is not part of the app; copy it into the library's
`loadable/kinect/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py kinect
```

It needs an Xbox 360 Kinect plugged in: the device with the role
`kinect-360`. For its colour camera, this Mac's device settings say so, in
`machine.json`:

    "devices": { "kinect-360": { "colors": true } }

`colors` is optional: without it channel B's slot 2 is black.
`cloud.colors` (off here: a dark room makes dark points) tints the points with
the colour camera. Stand 1–3 m away, with nothing close in front of the
sensor: an object filling its view at a few centimetres gave no reading over
most of the picture, and on 2026-11-24 the whole depth went blank for 3–6 s
in every 14 (in libfreenect's own library too). The cloud node is the patch's
own: `{"kind": "cloud", "device": "kinect-360"}`, wired into the scene. A
second Kinect, `kinect-360-2`, is picked on the node's menu (device ▸).

| Switch | Look | What it uses |
| --- | --- | --- |
| 1 | All of it | everything below, composited |
| 2 | You around the tesseract | the live point cloud; the depth picture on the faces; the depth as a field that bends the picture (nearer bends more) |
| 3 | A window | the depth made a mask (`matte`, `cut`), plasma inside your outline |
| 4 | Neon trails | the edges of the depth, fed back on themselves |
| 5 | The raw depth | near white, far dark, no reading black |

Channel B's slot 2 (`media.b.slot`) puts the colour camera on the faces.
Bass fattens the points, a mid band bends harder, a high band turns the hue
faster, and two bands spin W. `cloud.scale` is how big you are.

## The body fit

`kinect-body` is the quick test of the body fitted to the cloud (`skeleton.py`)
and the body mask: the cloud node on `kinect-360`, a `bodymask` on it cutting the
scene. Stand 1.5–3 m away.

| Switch | Look |
| --- | --- |
| 1 | Your cloud cut to the body mask: the polygon your hands and shoulders make |
| 2 | The whole cloud, the room with it |
| 3 | The raw depth |

The mask's `quad` is hands and shoulders, which works with the feet out of
view (the sensor at chest height sees them only from about 3 m); hands and feet
needs them in view. Select the Kinect's device node on GRAPH and tick *fit a
body* to see the skeleton, its state and each term's share in the pane.
