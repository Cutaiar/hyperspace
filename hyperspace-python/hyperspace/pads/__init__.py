"""Game controllers as one vocabulary.

`gamepad.Pad` is what the rest of the app reads: buttons by name
(``pad:S``), the hat, six axes, and — on a pad that has them — the
touchpad and motion lanes (``touch:``, ``motion:``) and the outputs
(light bar, rumble, trigger resistance). This package is how a pad
gets there from whatever the hardware speaks, one piece per job:

  models.py    which controllers exist: a `Model` per kind of pad (its
               USB ids, what it has, what its buttons are called), and
               `matches` — what a pad entry's ``controller`` (detection's,
               `detected.identity`) picks. A new controller is one
               `Model` and, if no road reads it yet, one driver.
  sony.py      the DualSense / DualSense Edge report format: input over
               USB and Bluetooth decoded into the pad's vocabulary,
               output (light, rumble, triggers, LEDs) encoded, the
               Bluetooth CRC. Pure bytes in, values out.
  gesture.py   the touchpad's and the motion sensors' lanes: position,
               pinch, twist and tap; tilt, spin, shake and energy.
  lanes.py     the pad vocabulary's lanes (the axes, the dial's) and what
               a person calls each control a source names (`control_name`).
  hid.py       the hidapi road: one reader thread per Sony pad or
               Joy-Con (USB or Bluetooth), used by the pads' program alone
  tape.py      a recorded session, read back as if it were the pad
  frames.py    a pad as both ends of the channel write it

`models`, `sony` and `gesture` are leaves: they import nothing from the
package and nothing outside the standard library, so the codec and the
gesture maths are tested without a controller or hidapi. `lanes` is a
leaf over `models` and `gesture`; these three are the leaves the panel
calls as it reads a constant (`tools/panel_reach.py` `PURE`). `hid` imports
`hid` (the hidapi wheel) only inside a scan or an open.
"""
