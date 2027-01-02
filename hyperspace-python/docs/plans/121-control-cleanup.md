# Control cleanup: radio selectors and knobs

Asked for by the owner: find every linear fader and every dropdown, replace
the unjustified ones, and give a discrete, unordered choice a control that
reads at a glance and turns well on an encoder. Words are fine in a radio
cell where a picture would not be clear.

## Which control

| The value | The control |
|---|---|
| An amount, size, rate, time, angle or hue | A knob |
| A position | An XY square or XYZ volume |
| On or off | A switch |
| A few unordered choices (3 to about 12) | A radio selector: pictures where every choice has one, else words |
| Two choices | A radio selector of two cells, or a switch where one of them is "off" |
| Ordered choices (sizes, quality, divisions) | A radio selector that stops at its ends on an encoder |
| A large bank (shapes, Dream's layers) | A browser or atlas |
| A list that changes (devices, sources, nodes) | A dropdown |
| A numbered slot or channel | A picker or a number box |
| A level mixed against others | A fader |

## The radio selector (built)

`ui_radio`, drawn by `ui_fields.radio`; a param asks for it with
`widget="radio"`, an effect file with `radio` before a choice's label. An
encoder with a ring steps it every `midi.DETENT_TICKS` ticks, wrapping, and a
bar under the chosen cell shows the travel. On it now: the copies' layout and
motion, and the Shape of Blocks, Wave and Waveform.

To judge on the APC40 first: the travel per choice (8 ticks), the wrap at the
end stops, and the ring's style.

## Work, in order

Each numbered step is one change, looked at in the real panel.

1. **The selector on hardware.** Tune the travel; a single-dot ring for a
   radio param. Decide whether ordered choices clamp (a flag on the param).
2. **Duplicates and wrong kinds (built).**
   - The sequencer's envelope strip draws the knobs `ui_env` draws.
   - MIDI channel and CC number, the surface editor's split, cols and rows:
     `ui_fields.number_box`.
   - Palette's colour count: `ui_fields.inline_count`.
   - The clip's slot is the bin's cells.
3. **Effect strips**, one file a change, knobs and selectors together, with
   sections past five controls; lower the counts in
   `tests/contracts/test_no_new_sliders.py`. Order: the most played, then the
   most sliders (oilslick, grain, blocks, wavetable), then the rest.
   Selector candidates: actions, rules, fields, profiles, motions, styles and
   the blend mode every effect has (`ui_fx`).
4. **Hues and angles** still on sliders: Palette, Nest, Acid.
5. **Designed panels that mix sliders in:** shape, camera, copies, clip.
6. **Node panes:** combine, matte, cut, hand and body masks, key, segment,
   delay, point cloud; pattern, modifiers; ghost hands' style, material, draw.
7. **Settings:** hand feel and grip, pad feel, output, surface feathers,
   Kinect, tempo. Sliders become knobs; fixed choices become selectors.
8. **Then** a knob is what a continuous param is when it says nothing, with a
   `slider` flag for an exception; delete `Panel._fader` if still uncalled.

## What stays

Faders for levels (effect mix, crossfader, master and display dim, clip
sound). Dropdowns for lists that change (audio devices, screens, analyzers,
routing sources and targets, envelope and LFO pickers, playlists, add menus).

## Pictures

Only where every choice of a param has one (`ui_radio.GLYPHS`). Candidates
that can be drawn from geometry: Nest's polygons, Wave's line, rings, spokes.
