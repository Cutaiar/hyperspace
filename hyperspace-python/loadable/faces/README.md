# The face-cameras test patch

`face-cameras` shows a shape's faces taking pictures from several cameras
(`shape.<n>.face_inputs`, DECISIONS "A shape's faces show up to four
pictures"). It is not part of the app; copy it into the library's
`loadable/faces/`. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py faces
```

Load `faces/face-cameras`. It needs no media and no device.

| Node | What it is | What to check |
| --- | --- | --- |
| `shape.1` | the cube on screen, opaque faces, **Face inputs: cycle** | Its six faces take inputs 1, 2 and 3 in turn: each face you can see shows a different camera. The first frame the faces are plain (the delays hold nothing yet). |
| `shape.2` | a tesseract wireframe around the cube | Only the three cameras see it, never `camera.1`. |
| `camera.2` → `scene.2` → `delay.1` → `shape.1.faces` | the front view | Turn `camera.2.yaw`: only the faces on input 1 change. |
| `camera.3` → `scene.3` → `delay.2` → `shape.1.faces2` | the side view (yaw 90°) | As above, input 2. |
| `camera.4` → `scene.4` → `delay.3` → `shape.1.faces3` | the view from above (pitch 1.5) | As above, input 3. |

The cameras see the cube too, so each face shows the cube again inside
itself, a frame behind: the delays are what let a camera watch the faces it
feeds.

Then try `shape.1.face_inputs` on its panel (look ▸ Face inputs): **all**
puts the front view on every face, **alternate** the front and side views by
turns. Cut `delay.3`'s wire and cycle runs over the two left. Change
`shape.1.form`: the inputs spread over the new shape's faces.
