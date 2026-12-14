# Changelog

## v1.3 — 2026-12-05

### Panel

- GRAPH is always on screen: the rail is gone and every other page (presets, look-back, faces, analyzer, media, fx, LFO, sequencer, audio, camera, output, view, routing, hands, system) is a section of GRAPH's side pane, and the FX page is retired (#345, #350, #360)
- The side pane shows one view at a time at full height — the selection or one section — picked from a row of tabs; ⌘[ / ⌘] step back and forward through every view and every node you selected, and each section keeps its own scroll (#439)
- The pane's chips hold still: each is as wide as its name, with a dirty dot in its corner, and what's selected, where the playlist is and who's on air move into their tooltips (#439, #440)
- LOOKBACK is drawn as its two picture nodes, LOOK-BACK and DREAM, with `dream.on` on the dream's head (#350)
- Hold Shift while dragging a panel slider or fader and it moves a tenth as far, with no jump when Shift goes down or up, one undo step a drag (#348)
- The panel says "analyzer", not "band", for the audio analyzer and its tuning; nothing saved changes (#368)
- `--laptop` (or `--single`) launches for one screen with no projector: the render window opens as a plain window, extra outputs and saved window spots are left alone, and the control panel comes to the front (#299)
- Shift-drag fine control now reaches a route's depth, rest and feel knobs, a macro's from / to and GRAPH's backdrop too; those sliders draw filled with their value, like a param's (#375)
- The side pane fits at its narrowest, 240 px: the analyzer section, its meter tags and the patch buttons no longer run into each other (#375)
- ⌘Z takes back the last edit of the preset you're on, or, with the mouse over a rig-tuning section (the analyzer, hands …), that section's last edit, so a ⌘Z mid-set never undoes a tuning tweak from an hour ago; undoing a whole show load is now two ⌘Zs (#373)
- After you move to another deck or section, ⌘Z takes nothing back until you make a change there ("nothing to undo here yet: make a change on deck 2 first"), so a stray ⌘Z can't undo something from ten minutes ago; hovering alone no longer changes what ⌘Z reaches (#386)
- A cursor left in a text field (a find box, a name) no longer counts as working the panel, so a controller move while it sits there can't steal ⌘Z's target (#398)
- GRAPH opens, and refits with a glide whenever another patch loads, with every node in view beside the side pane; the fit zooms in no further than 1.3× on a 1080p show display or a Retina screen, 1.5× on a large one; resizing the window no longer zooms or moves the canvas, and the panel's stray scrollbar is gone (#411, #429, #439)
- CONTROLS is the control window itself, not a window inside it: no title bar, nothing to drag or close by accident, and it follows the window's size; H still shows and hides it, and the floating pad diagram gets an × (#426)
- Plainer words: "session" and "rig" are gone (now "meta controller", "this Mac", "bus cable"), "preset" becomes "patch" (the **PATCHES** section, "patch: saved TRIP 2") and "show" becomes "install" ("install: saved party"); saved ids and files are unchanged (#407, #436, #437)
- No all caps: the panel draws its words as written ("knob smoothing", not "KNOB SMOOTHING"), from field labels to GRAPH's area titles and pattern names; pad and APC40 button legends and acronyms (LFO, MIDI) stay in capitals, and no saved file changes (#451)
- The side pane is drawn with a new measured kit (dkit, after shadcn/ui): icon tabs for the views, list rows whose actions show on hover, CAMERA, VIEW, every param slider and switch, chips and GRAPH's header; `HYPERSPACE_KIT=0` draws it all as before (#446)
- Ctrl-C in the terminal quits the app as Esc or Q do: no traceback, the audio and devices are closed and the window spots saved; a second Ctrl-C more than 2 s later quits at once (#456)
- Nudge chips each open their own popup, and a patch strip's save chip no longer covers ▶ in a narrow pane (#414)
- Sliders show what they hold: a centred value (−1…+1) fills from 0 and a multiplier from 1, each with a detent a drag snaps to within 6 px, and a whole-number one (Taps, Segments) has a tick per step; the pad's knobs read the same (#469)
- The control window costs about a third less CPU a frame (median 5.8 → 3.9 ms on a busy patch): the panel keeps what hasn't changed and draws in C++, ⌘Z's bookkeeping only looks for changes on a frame where something was written, and the pane's switcher and footer are cheaper; nothing on screen moves; restart after pulling (#502, #506, #510, #512)
- A launch with no startup patch opens on a turning hypercube instead of black, laid out tidy and clean; nothing is written to the library until you save (#560)
- The side pane says which section it's showing as its title, over one row of icon tabs that holds as many sections as the pane is wide, the rest under a … tab; the sections ▾ dropdown is gone (#562)
- Start the app from Raycast with one command, in rig or laptop mode; a second press brings the running app forward instead of starting another, even when pressed twice at once (#516, #568)
- Select the shape on GRAPH for its own panel — shape, transform, spin, look, fractal and copies — and the VIEW, rotation, camera and fractal pages are gone; Reset world moves to HANDS (#577, #611)
- A selected node opens with one name line: a breadcrumb link to its section, one controllers menu ("point here") and a kind tag, in place of the stack of chips (#582)
- Clicking the Leap, the analyzer, an output or the master / band / output / hands group goes straight to its section, and with nothing selected the side pane is empty (#576, #581)
- Every node's params in the side pane, and the Kinect pane, draw as full slider fields, selects and switches with whole labels instead of clipped inline rows (#571)
- The floating Players window and the O key are gone; the board lives in the PLAYERS section (#588)

### Displays

- Each connected display has its own row in the output section: choose what it shows (the control window, an output, or nothing), fullscreen and flips — no more monitor dropdown; the choices live in `<library>/displays.json`, shared by both Macs (#424)
- A display can be unplugged and plugged back in with no restart: back within `[output] unplug_hold_s` (3 s) its window returns where it was, and the control window moves to another display meanwhile; not yet tried with a real cable (#425)
- `config.toml` can name a screen: `monitor = "MStar"`, exact, with `"MStar #2"` for the second of two counted left to right, so a replug can't swap outputs at the next launch (#404)
- The picture no longer depends on output 1's window: a failed draw holds the last frame instead of flickering, and a locked Mac or sleeping display can't run the loop past 240 fps (#420)
- Each display has its own projection surface: click **surface** on its row in the output section to corner-pin the picture onto an angled surface and draw feathered masks (plain to let light through, inverted to black out), with a **test card** grid and handles on the projector; saved in `<library>/surfaces.json` across both Macs, after crossfade and dim, while Syphon/NDI keep the unwarped picture; restart after pulling (#545)
- One projector can map several flat faces (slices) onto a box or wall: split the picture across or down, place each face on the wall and source canvases with per-slice feather, solo and draw order, and corners within 4 px weld and snap together (hold ⌥ to pull apart or stop snapping); restart after pulling (#546)
- Any projection slice can carry a mesh **warp** (a spline or linear grid of control points over its pin) to bend onto a curved surface or straighten a lens's barrel bend — click a grid line to grab a whole row or column, ⇧-click or box-select points, ⌘-drag to spread or squeeze, and resize cols × rows to resample; restart after pulling (#547)

### Decks

- HOLD, TAKE and DROP are gone: there are two decks, one on air and one off air; the APC40's crossfader fades between them (`output.xfade`) and MASTER dims the room (`output.dim`); GRAPH's head shows which deck you're looking at (click it for the other), **copy** on air to off air, the crossfade slider and a timed fade (#380)
- F1–F8, Home, next / prev and the preset list, from keys or pads, always load into the off-air deck, and are refused in words while the fader is between its ends or a timed fade runs; the panel's own load still lands on the deck it shows (#380)
- You can always tell the decks apart: the deck off air is framed in red with an ON AIR inset; the loaded look's strip ("deck 2 · off air"), the desk diagram's header ("the desk plays deck 1"), ROUTING's desk section, the window title and SYSTEM's GPU line all say which is which (#380, #393)
- Playlists for installs: the **playlist** chip on GRAPH's deck row opens a list of looks, each played for its own dwell in seconds, fading between them — choose or make a list, play / stop, back / on, add a look; the chip is lit while a list plays, and lists live in `<library>/playlists/` (#392, #400, #445)
- The playlist popup scrolls: a long list stays on screen, one 34 px row an entry, with the look on air kept in view and "add a look" always below (#467)
- A fade between decks or a window resize no longer leaks about 16 MB each, which would have ended a long-running install within days (#400)

### Players

- A player select screen: the footer chip reads who is on air and off air ("on air 1 4 · off air 2 3"); click it or press O for the board, then drag a player between ON AIR and OFF AIR, or a controller onto a player, with the mouse; it is also the last section of the side pane (#379)
- A player's place and controllers are kept on this Mac in `players.json`, beside `bindings.json`; a pad's lights follow its player, and a patch row can name a player (`axis@p2`), drawn on GRAPH as its own placeholder when that player has no controller (#376, #379)
- Add a controller from the app: the player board's tray lists pads and MIDI devices not yet set up — drag one to a player to adopt it; the list lives in `<library>/devices.json`, shared by both Macs, with a per-Mac on/off chip, and a quit saves this Mac's copy (#418, #423)
- ⌘Z over the player board takes back moving a controller or a player ("player 2 to off air") (#417)
- Looking for MIDI devices can no longer crash the app when macOS refuses MIDI access; it says so instead (#414)

### Node mode

- Point a controller at a node: from the chip in GRAPH's selection section, the APC40's K1–K8, D1–D8 and S1–S8 fill with that node's params, saved in the patch, per player and per deck; drawn as their own green cables, outlined on the desk, left from the chip or the cable's menu (#396, #397)
- Node mode on pads: a pad's sticks and axes push the node's params and the look comes back on release; buttons that already do something are never taken, and the camera orbit stands down only on the filled axes; not yet tried on a real pad (#433)
- Node mode fills dropdowns too: on a desk, a knob left over picks one choice per stretch of its throw; on a pad, each dropdown takes a free button (LB, RB, the stick clicks, …) and a press steps to the next choice, wrapping round (#468)

### Presets

- Load a patch from GRAPH's deck row: **open** (or ⌘O / Ctrl+O from anywhere in the panel) opens the Mac's own file dialog on `loadable/` and loads the pick onto the off-air deck; the side pane's folder tree and the strip's ◀ ▶ are gone (#349, #444, #553, #558, #559, #563)
- **duplicate**, beside **open** and **new** on GRAPH's deck row, saves the deck's look in one press as a new patch next to the one loaded (moo → moo 2), never over a file; Learn puts the same press on a desk or pad button (#467, #563, #564)
- A patch or folder moved or renamed in Finder is followed: the loaded patch and every install keep pointing at it, and unsaved edits stay (#444)
- Six kinetic presets to copy into `<library>/loadable/`, played with the hands, a pad or a Joy-Con: `kinetic-clay`, `-comet`, `-tunnel`, `-looking-glass`, `-wand` and `-finger-drums`, in `loadable/kinetic/` with a gesture table each; `tools/copy_patches.py kinetic` copies them into the library (#448, #482)
- A preset now holds the hands' look, the clouds' look and the bus cuts; presets move to `/10` and shows to `/3`, migrated with a backup (#351)
- One saved format: module presets are patches of one group (`patches/<group>/`, `hyperspace.patch/2`), and a group holds any node the preset saves; run `tools/migrate_library.py --apply` once, both Macs on this build, between shows (#352)
- A patch can hold the scene, shape, backdrop, pattern, look-back and dream, so a dream + fx + composite patch can be saved; spawning one where the host already has that node is refused in words (#355)
- Spawning a patch with a dream into a preset that has one offers **Replace and spawn** on the sheet, one press and one undo step (#361)
- A new **wire as saved, replacing …** chip lands a patch's outlets even on taken ports and names each cable it cuts; the plain chip still never cuts (#364)
- The one library migration (`/11`): `presets/` becomes `loadable/`, shows become `installs/<name>.json`, and old trash and backups are cleared after one backup; quit both Macs and run `tools/migrate_library.py --apply` once (#434)
- **duplicate ▾** holds **save** (over the loaded patch), **save as** (a name you type; a taken name is refused) and **save to** (a folder you pick inside the library, new folders too); the ▾ wears a red dot while the deck has unsaved edits (#481, #563, #564)
- **save to** can replace a patch: pick a file that's already there, say yes to the Mac's "Replace?", and the deck is written over it with the old text in the trash (#553)
- No `[library] path` means no library: nothing is ever saved into `~/Hyperspace`, saves are refused in words and SYSTEM shows "library: none set — saves are off"; old library folders left in `~/Hyperspace` are flagged in red, and `tools/move_library.py` now moves them aside into `old-local-library-<date>-<time>/` (#480)
- Loading a patch with no units marker now says which route depths it rescaled (old → new), instead of changing them silently; a save writes the marker (#468)
- The app reads only the current file schemas (`hyperspace.loadable/13`, `hyperspace.patch/4`, `hyperspace.install/1`): older patches, fragments and installs are refused untouched and point to `tools/migrate_library.py`; run `tools/migrate_library.py --apply` and update both Macs together (#539)
- Every node now has a numbered id (`switch.1`, `acid.1.mix`, `hands.1.alpha`, `shape.1.scale`), and the app reads only the current form of patches, installs, `bindings.json`, `config.toml`, `hands.json` and surfaces — older files are refused in words; quit both Macs and run `tools/migrate_library.py --apply` once (#597, #598, #599, #600, #601, #602, #604, #605, #606, #607, #608)

### Tempo

- Tempo sits on GRAPH's head as one block: a tap pad with the BPM on it that taps on the press, its border the beat light, ⌘-click to type a tempo, + / − (a tenth with ⇧), a meter picker and one (#578, #610)
- Time signatures: pick 3/4, 5/4, 7/8, 12/8 and more; LFO bar divisions and sequencer spans follow the meter, and the sequencer grows to 16 steps with ◀ / ▶ paging on the APC; restart after pulling (#610)
- A new patch starts with no LFOs — add them from GRAPH's picker; an LFO's editor is its node, and the LFO page is gone (#578)

### Analyzers

- Audio interfaces are devices: every input channel of an interface such as the Scarlett 18i20 or BlackHole 16 can be listened to (#590)
- Any number of analyzers, each listening to chosen channels of an interface (or mic, file or mix) and named for its use (`kick`, `vox`); their lanes appear by name in the route picker, and SYSTEM lists them under their interface (#591, #593)
- Select an analyzer to see its meters, drive, dynamics and trim and a band picker with + / −; its knobs have their own undo stack (#593, #595)
- Spawn the Scarlett 18i20 or FL Studio via BlackHole 16 group for the interface plus one analyzer per input in one go; removing the group leaves them running (#592)
- Many analyzers stay cheap: all of them run in one pooled step, one FFT per tapped channel (#594)
- The analyzer's eleven band presets are ordinary band presets: "Analyzer patch" (APC40 clip rows 2–3 under SHIFT) loads one, STOP ALL CLIPS reloads it, and the scene combo is gone (#596)
- Loading a band preset keeps its own band layout instead of the default Balanced preset's centres overwriting it (#603)

### Routes

- Base chase: while `deck.chase` is held, the performer's motion goes into the base, so on release the look stays where you left it; one undo step per hold (#356)
- A preset can no longer route onto a meta param (rig tuning such as `master.gain`): Learn, ROUTING and GRAPH don't offer one, a saved row drops at load with a note, and `tools/meta_routes.py` lists what a library would lose (#371)
- `deck.chase`, `totem.*` and `poi.*` join the preset keys as controls no preset can route to; your own key, pad and desk rows on them still work (#388)
- A route can be gated on a pad button so it acts only while the button is held; the new `kinetic-clutch` preset uses the DualSense Edge's back buttons as clutches for gyro turning and 4D spin (#574)

### Gamepad

- BACK holds the base chase; by default the pad no longer taps tempo or swaps presets, and an existing `bindings.json` follows once, with a backup (#369)
- Paired axes: two buttons of one pad (`pair:UP/DOWN`, `pair:A/UP`) act as one two-way lane, through **Learn pair** / **Learn pair (spring)** on the param menu or a **pairs** port group on GRAPH's pad node (#372)
- Experiment: the Joy-Con as a poi's handle — the shape is the weight on a spring string and swings and flies out as you swing the pad; switch it on with "poi off" in the pad window's header or `[poi]`, tune it in its own **Poi** window, with a handle / string / weight guide over the output (#336, #338, #339)
- A sleeping Joy-Con wakes without a restart, the pad window follows a controller connected after launch, and a hard swing no longer loses the pad's attitude (#338, #339)
- Making a pair over a button that is already mapped now asks first: **Keep both**, **Let the pair take over** or **Cancel** (#387)
- The dial readings (petal / blend) are saved in the preset (`pad.dial.left` / `.right`) and picked in the pad node's details on GRAPH instead of SYSTEM; a pad reads the deck it drives, a dialed stick shows its eight sectors, and `dial_left` / `dial_right` in `config.toml` now only set what a preset naming no reading gets (#395)
- Joy-Con version 0: SL / SR change shape, stick click resets the view, − resets the totem, Capture toggles it, L holds the base chase, and the gyro learns its own rest; not yet tried on a live pad (#431)
- The DualSense Edge's hold-MENU save works again, in any role (#431)
- Buttons are named by compass on every pad: `pad:N` / `S` / `E` / `W`, `hat:N` …, pairs `pair:N/S` and `pair:hat.N/hat.S`; the panel says "south button", "d-pad up"; each Mac's `bindings.json` moves once at first launch, kept as `.bak-v3` (#435)
- The poi stays on the screen: its hand and shape are held to the frame, and a still pad stops it in 0.35 s instead of 1.5 (#430)

### Desk

- APC40: hold SEND B and every knob moves its param a tenth as far (`desk.fine`); let go and the next detent carries on with no jump (#344)
- The on-screen APC40 draws SEND B as FINE, lit while held, rather than as a free button (#375)
- A generic MIDI desk such as the DDJ-FLX4 learns at full resolution: Learn listens for a moment, then a 14-bit fader becomes an `abs14` row, a jog a `rel64` / `rel` row, anything else `abs` as before; notes and the APC40 still learn at once; not yet tried on a real FLX4 (#438)
- Learn ▸ Learn Player 1–4 ▸ a controller learns from that one controller, named by model or port ("DDJ-FLX4"); **Any desk** is the old Learn desk, and a plugged-in controller nobody holds is listed greyed (#438)
- Idle lights: give a MIDI desk `idle = { lights = "ddj-flx4" }` (or `idle = true` on the APC40) in `config.toml` and its LEDs play a `wave` or `breathe` animation after 30 s untouched (`after`), go dark the moment you touch it, and stay off while Rekordbox (`yield_to`) is open (#464)
- A generic desk such as the DDJ-FLX4 learns its knobs and faders by being played, so node mode fills it, with 14-bit faders at full resolution (#570)

### Graph

- T tidies GRAPH and leaves the canvas where you were looking; 0 frames every node, as a load does; T no longer toggles the overlay and 0 no longer restarts the track (the panel's toggle, the APC40's MASTER select and the AUDIO section still do), and a bindings file holding either old row has it dropped with a note (#455)
- GRAPH's right-click menus (a pin's, a cable's, a node's, a group's, the node picker …) are drawn with the new kit, with submenus that open on hover or →; while a menu is up, no wire or node words show through it; `HYPERSPACE_KIT=0` draws them as before (#452)
- Matte and segment nodes show their mask as a thumbnail on GRAPH, a segment's `fg` and `bg` pins show their own pictures, and a mask that can't be shown says why (#405)
- Tidy (the chip, now **Turbo Tidy**, with flames on hover) lays GRAPH out left to right by signal flow — controllers and audio, then modulation, picture makers, effects, outputs — with about half the cable crossings; a cable that runs backward is drawn as a sling under (or over) the nodes it spans, and a tidied graph is wider and taller than before (#463)
- Adding an effect opens **effects…**, a picker of tiles grouped by family: each shows the effect over a test card and plays its loop on hover, search finds by name or tip and Enter takes the first match; it replaces the effects ▸ submenu in the add menu and a cable's insert ▸ (#461)
- An effect that isn't wired yet still shows a thumbnail, through its input or the test card, and only effects that read a second picture (Blend, Displace) have an `aux` port; a saved aux wire still loads (#461)
- A **gpu cost** chip on GRAPH's head marks every render node by its GPU time: the costlier, the brighter, with a badge ("#1 · 2.10 ms" for the top three) and the frame's total under the head; a node that drew nothing says "made nothing"; off by default and costs nothing when off; its badges sit on the node's top edge, never half hidden under it (#470, #496)
- **black is clear**, on any picture node's menu (or MEDIA for a channel), makes the picture's dark parts see-through, so fire on black no longer covers the scene with a black box; tune it with `key.<node>.level`, `soft`, `feather`, `keep` and `invert`, and a composite can now lay **screen** (#479)
- The copy node is gone: an effect runs on more pictures through its own slots, extra port rows on the one node sharing its knobs — **add slot** / **remove slot k** on its menu, **slot on ▸** in the picker, or select it and press ⌘C then ⌘V; saved copies turn into slots at load (patches move to `/12`) (#478, #487)
- Selecting the hands node shows the whole HANDS page; the shape's node holds `camera.*` and the first scene's holds `eye.*`, and the separate camera node is gone (#486)
- Nodes with nothing to say say nothing: no grey "point … here" chip on a node with no params, and no "not live" lines on picture nodes (#484)
- A slimmer GRAPH head: the eight area chips move into an **areas** menu, and expand all, patched only, patch only, output behind, tint cables and gpu cost into a **canvas** menu whose chip says what's on ("canvas: patched only · patch only"); the counts and warnings sit beside them, and nothing runs off the page's edge (#511)
- A node's buttons (+, −, all ports, group folds) appear when you hover, select or press it, or move focus with the keys or a pad; off hover their words stay, faint, and no node changes size (#505)
- Zoomed far out (words under 6 px), nodes keep their size, wired pins, cables and thumbnails but drop the unreadable words, + / − and unwired pins, and a node off the canvas draws only its wired pins — zoom in to reach them (#507)
- Node thumbnails refresh at 25 Hz, spread over the frames, instead of every frame, and field thumbnails measure their range once every 30 frames as meant, not every few — which had stalled the GPU nearly every frame (#495, #508)
- A delay node can take its picture less often: **every** picks frames, Hz or a tempo step (1/16 … 4 bars), with **frames** (1–120) and **hz** (0.1–120), and it holds the last picture between takes; saved with the patch as `delay[.n].every` / `.frames` / `.hz` (#514)
- A delay can keep its last pictures (**depth**, 1–64, newest first) for two new effects that read the past: **Read** steps back to any of them (a field on its At is a slit-scan, the old Time Displace) and **Trail** lays them over or adds them, fading by age; examples `stack-echo`, `stack-trail`, `stack-slit` (#519, #524)
- The look-back is retired onto ordinary nodes: a saved look-back opens as Curve → Fade → Resize → Delay → Trail → Cut, folded in one **look-back** group (+ shows the parts), and the load says what it converted; the tracers starter is now Delay → Trail → Composite, grouped as **trail** (#522, #523)
- Where a migrated look-back or dream needs it, the load turns the master effects switch (`fx.on`, `fx.mix`) on and evens out the patch's other effects so it looks as it did, and says so; the master switch now gates the trail and dream too (#522, #523)
- The faces' cover (`scene.cover`) wires into any mask port, a cut is drawn in its own run (a trail cut by the cover under Plasma no longer draws black), and a delay read by Read or Trail keeps recording even when its reader isn't drawn (#521)
- A searchable add menu: type to find any node or effect by name, each row showing where it lives ("effects › zoomblur"); press A over the canvas to open it at the pointer, or let go of a dragged cable in empty space to add a node already wired to it (#554)
- Each node has a title row with a chevron to open and close it, over a band coloured by its area (controllers amber, audio green, modulation violet, media blue …); cables end exactly on their pins, and a hovered pin rings in its port's type colour (#556)
- The canvas ground is a dot grid that thickens and thins smoothly as you zoom, instead of ruled lines (#557)
- The crossfade is one line on GRAPH's head: a fixed-width fader between the two decks, each saying whether it's on air — click one to look at it, and red now marks the deck you're looking at; **fade** and copy on air are icons, and Turbo Tidy is a pill like the rest (#563)
- Experiment: with `[trackpad] multitouch = true` in `config.toml`, one trackpad gesture pans and zooms GRAPH at once; off by default, read at launch (#561)
- A pick from the add menu comes up under the pointer and stays in hand until a click puts it down, lighting the cable it would splice into; Esc puts it down unspliced (#583)
- Expanded nodes draw wires from their own ports, port groups fold like accordions, and a pin is lit only while a wire is drawn on it; the all ports / patched only chips are gone (#569)
- No placeholder lines or through wires: an unwired node stays off the canvas until wired or picked, a switched-off effect stays on its own cables, and nodes outside the patch wear a lock (#572)
- The picture behind the nodes is a Canvas node, fed by output 1 by default; wire any picture into it, and its on, alpha (now 0.75) and fit are its own rows (#579, #589)
- Composites replace the backdrop: each composite has its own `under_alpha`, and the backdrop node is gone (#601)

### Effects

- New **Grow** effect: grass, sprouts, blobs, noodles, mould, coral or cells grow out of the picture and push its pixels (a lens-like bulge, or a lift along Angle); ride `fx.grow.grow` with an LFO to grow it in and out — at 0 the frame is untouched (#381)
- Four new light effects: **Prism** opens edges into a rainbow around a lens you can move (Centre X / Y), **Oil slick** tints what's lit with a thin film's rainbow and leaves black black, **Bloom** spills a soft glow from whatever is over Threshold (chain two for a frame-wide veil), and **Grain** adds film grain, with **Steps** and **Dither** for a crushed, dot-screen print look (#454)
- New **Wave Table** effect: a disc of the picture at each root is dragged along grass, noodle or curl paths into an extruded tube; scrub or LFO `fx.wavetable.pos` — at 0 the frame is untouched (#406)
- Three distortion effects that move the picture's pixels: **Shake** moves the whole frame (buzz, orbit, punch or jolt, with Smear and Split), **Wave** lays one waveform across it along lines, rings or spokes, and **Blocks** cuts it into cells that shift, zoom, stretch, turn, bulge or swap — every Amount is untouched at 0, so a lane, hand or pad fades it in; 23 ready patches in `loadable/distort/` play them, copied into the library by `tools/copy_patches.py distort` (#458, #482)
- New **Mandelbrot** effect, a live Mandelbrot / Julia generator to explore by hand or controller: every term of z → z^p + c is a knob (Centre, Zoom to 10¹³×, z₀, c, Slice, Power 2–8, Steps); Pan, Dive and the drives move the picture as far at any depth, Size (540 / 810 / 1080 lines) sets its cost, and it feeds Palette's gradient or a built-in ramp (#462)
- Mandelbrot draws with nothing wired in, its coloured inside is smooth rings at any depth instead of flat grey and blocks, the c and z₀ drives are no longer far too fast off the screen's axis, and a deep zoom costs about a quarter of what it did (15 ms instead of 81 at 10⁷× on the M3 Max) (#471)
- XY pads: Prism and Wave get a Centre pad, Wave Table an Offset pad and Zoom burst a Burst volume (the third value a halo); click or drag the point, ⇧ for fine, and each axis keeps its own knob for routes and Learn; the Point field node's X and Y are one plane too; saved patches are unchanged (#469, #494)
- Fields: a new green **field** wire and field nodes — **Point**, **Line**, **Rings**, **Spokes**, **Cells**, **Noise**, **To field**, **Waveform**, **Combine** and **Cell action** — build a distortion by hand, and Displace takes a field and gains **Split**; Wave and Blocks can be rebuilt this way, and five examples (`field-rings-lens`, `field-line-shear`, `field-self-bend`, `field-wave`, `field-blocks`) are in the library's `loadable/field-examples/` (#489, #490, #491)
- A field node with nothing in its input says **wire a field into its input** instead of "reaches nothing", and the FX pane groups it under **fed by nothing**; a field node's thumbnail fills its square, so a small field no longer shows flat grey (#492)
- **Noise** gains **Out flow** and **Drift**, **Scale** is a new field op, and a `field-trip` example rebuilds Trip warp from fields, near but not identical, while the Trip warp effect stays as it was (#493)
- Any effect's knob can take a field: drop a field cable on the knob's row on GRAPH and it becomes value + depth × field at each pixel; the cable's menu has **depth ▸** (1, or ±⅛, ¼, ½ or all of the knob's range); choices, counts, clock rates and Mandelbrot's knobs refuse, saying why; example `field-knob`; restart after pulling (#497)
- A picture effect with nothing wired into its input now says **fed by nothing — wire its input** on GRAPH and in the FX pane, as field nodes do, and a Mandelbrot with nothing in is no longer drawn faint (#501)
- New **Colour** generator: one flat colour set on an HSV volume (Hue, Saturation, Value), with **Spin** to turn the hue on its own; wire it straight into an output, a composite or an aux (#501)
- Hue cycle is retired: saved looks load as the new **Hue turn** effect turned by a band field (Line + Rings), within 2 levels of the old picture; a desk row on Spread now spans −4 … 4 and a row on Rings is dropped, and the load says so; example `hue-cycle`; restart after pulling (#509)
- The dream is an effect: **Dream** on any picture, with its knobs under `fx.dream.*` and a new **Hold**; a saved dream opens as its chain (Resize → Dream → colour → Fade → Composite) folded in a **dream** group, "dream on a picture" and "tracers + dream" starters land it the same way, and only one dream runs live at a time — a second passes its picture through and says so (#523)
- The LOOKBACK page is gone, and the old dream presets in `patches/dream/` stay on disk but are no longer listed or opened (#522, #523)
- New **Curve** effect remaps a picture's brightness (Shape; the old look-back contrast), **black is clear** gains a **linear** ramp beside smooth, and Matte can measure **peak** with a smooth or linear ramp (#519, #520)
- Any number of backdrops: the picker, the backdrop starter and a cable's menu add `backdrop.2`, `backdrop.3` …, each with its own alpha on its node, and a patch's backdrop lands as the next one (#527)
- Any number of cameras onto one world: add another scene from the picker and it gets its own eye (`eye.2.fov`, `.distance`, `.yaw`, `.pitch`) and its own cover and depth pins, and starts out seeing what the first scene sees; the shape is posed once and drawn through each eye (#528)
- A **point cloud** node (scene ▸ point cloud) draws the cloud or Kinect device you pick on its menu (device ▸), only where it is wired into a scene, with its own size, look, pose and copies (`cloud.2.*` for a second); an old show gains a cloud node for each listed device it drew, and the first save keeps a `.bak-v12-clouds` backup (#525)
- A narrow, soft matte keeps its edges on the Mac's GPU too, and an empty wired frame says "no graph: nothing is wired" again (#534, #535)
- New **Octaves** field node: sums Perlin noise across 1–8 octaves (**Scale**, **Octaves**, **Roughness**, **Drift**, **Out** value / flow) for layered bumps and finer detail; runs with nothing wired in, shifts or warps when fed a field and takes a field on **Roughness**; example `field-octaves` (#542)
- Palette shows its colours as pictures: a hue **wheel** for compress, and **dots**, a gradient **bar** or grading **wheels** for gradient, with a swatch book of 9 palettes; drag a handle or move it with two fingers on the trackpad, and **sliders** brings back the old rows (#550, #551)
- The FX page and the master effects switch and mix (`fx.on`, `fx.mix`) are gone: each effect runs on its own switch and mix (#577)
- An effect's strip is dimmed only while a switch holds it dark; a cause elsewhere in the panel gets an amber notice with a chip that fixes it (#573)

### Shapes

- Nine fractals to zoom into forever with the same detail at every depth: the Sierpinski tetrahedron and 5-cell, the octahedron and icosahedron flakes, the Menger sponge, and Cantor dust and the Vicsek cross in 3D and 4D; VIEW's **Additive** switch draws one on the GPU, unsorted and glowing, instead of sorted (#460)
- Fractals now draw **Additive** by default, which takes a heavy fractal patch's scene from about 21 ms to 8 ms a frame (#495)
- A fist grabs a fractal as an object from outside; once you're inside it, the fist holds the space and moving it flies you through the fractal's 4D space, with no jump at any depth (#460)
- A patch saves where you are inside a fractal (its dive) and loading it takes you back; a broken saved dive is refused with a note and the rest of the patch still loads (#460)
- A **fractal** section (in **sections ▾**) holds a fractal's controls: where you are, **Detail**, **Reach**, **Near**, **Additive** (moved from VIEW) and **To the top**; Detail, Reach and Near are saved in a fractal patch (#466)
- An endless dive: **Dive** (`view.frac_dive`, −2 … +2 levels a second), the fractal section's first slider, goes in forever or climbs back out to the whole shape; inside a fractal, zoom and turn act about the middle of the screen and the dive settles on its cell, so the screen stays full; saved with the patch, and an LFO, hand or knob can drive it (#474)
- Inside a dive, a pan's framing is saved with the patch, and ⌘Z while a dive runs takes back one edit at a time, framing included (#474)
- A new shape, the snub icosidodecadodecahedron (shape 109, last in Star polyhedra): a star polyhedron sized by the plastic number, its pentagram faces filled once and only its 60 corners dotted; restart after pulling, and a patch saved with it shows an error on a build from before it (#498, #499)
- A Faces opacity slider takes the faces from the faint see-through fill to fully opaque with facet shading, hiding what is behind them; at 0 saved looks are unchanged (#580)

### Media

- The analyzer can listen to the video sound: AUDIO → **Listen to video sound** drives the bands and the beat from the media mix, as the mic does (#343)
- A video's sound now follows its picture: no clicks at rate 1, any rate plays at that speed, reverse and scrubs are heard, and rate 0 is silent (#357)
- Launching with a camera, NDI or Syphon source listed no longer crashes at start-up with a `RecursionError` (#381)
- A patch's media opens on both Macs: a clip missing from this Mac's own folder falls back to the same file in the shared Drive `media/` folder, and assigning a clip that is in both now saves the `shared:` id (#419)
- **Listen to video sound** says on its hover and under the toggle that the off-air look reacts to the on-air video's sound too (#416)
- NDI between two Macs from the panel: MEDIA ▸ Live ▸ **Send output N** sends that output as `<this Mac> out N` (kept per Mac), and **Find NDI** on the other Mac lists it as `ndi:<Mac> out 1` to put in a channel — no config.toml edit or restart (#476)
- Drag image or video files onto either window, or ⌘V an image, and they fill the next empty cells of the channel picked on MEDIA (a pasted image is saved in `<home>/media/`), one undo step (#477)
- An Xbox 360 Kinect is a device: `kind = "kinect"` gives its live point cloud (`cloud:<role>`) and its depth picture as a media source (`kinect:<role>/depth`, colour too with `colors = true`), with a demo patch in `loadable/kinect/kinect-mirror`; needs `brew install libfreenect`, Logitech G Hub closed, and a restart (#503)
- Select a Kinect's node on GRAPH and the side pane drives it by hand — tilt, LED, IR brightness, video off / colour / infrared, exposure, restart and reconnect, and near / far / centre / step / mirror for this run — with its telemetry and a top-down radar of what it reads; not yet tried on a real Kinect (#513)
- The Kinect fits a live body skeleton in a worker process (tick **fit a body** in the Kinect pane to see the front-view skeleton, its state and term weights) and a new **Body mask** (`bodymask`) node wires a joint polygon (hands and feet, shoulders and hips, hands and shoulders, or head, hands and feet) into any cut's mask with `quad`, `grow`, `feather` and `invert`; demo patch `loadable/kinect/kinect-body` (#548)
- Per-patch Kinect crop quads: add rectangles in the Kinect pane's **crop** section (saved on the patch's cloud node) to hide furniture or walls behind them in the sensor's space so the body fit keeps tracking a seated or leaning person; the on-air patch's quads take effect on the next frame, and the radar draws them as red lines with hidden dots in blue (#549)
- Media channels are nodes the patch owns: a patch starts with one, more are spawned and deleted like any node, and a channel can be grouped and saved in a patch with its bin (#584, #585)
- A selected channel's side pane is its whole editor — picture, a 16-cell bin, transport and sound, and the library as a picker — and the MEDIA page is gone: missing media is a chip on GRAPH's head and NDI send is on OUTPUT (#586, #587)

### Hands

- Ultraleap room-frame palm lanes, `hand:<side>.room.roll` / `pitch` / `yaw`, read the same on both hands, with HANDS → feel & calibration → **level room** (#358)
- The orbit: close a hand and turn it, and the camera turns with it, staying put when you open it — a new `turn` route op, clutched by the same hand's grab; not yet tried on a real sensor (#358, #362)
- A deck dropping its hands node no longer takes the other deck's mirror with it: every hands node now follows the one `ghost.mirror` (#408)
- The grip: catch the shape in a fist and it moves with your hand — welded, or on a loose spring with `grip.coupling` — and flies on when you let go, coasting down at `grip.drag` and staying whole on screen; the other hand's grab shapes how it spins; set per patch in the HANDS page's **grip** section, off in any patch that doesn't name it (#442, #443)
- New lanes from the grip: `grip:held` and `grip:flying` as gates, `grip:speed` and `grip:spin` reading on after a throw; a new look springs a moved shape home in about 0.3 s, and a `world.reset` button sits under Reset view (#442, #443)
- Ghost hands land where they're tracked: each finger starts at its tracked knuckle (the pinky was up to 15 mm off), and a short wrist cuff replaces the stray forearms (#449)
- A new **BONES** ghost style draws the hand's 27 bones; SKIN is gone, as it couldn't hold a frame at any projector size (#449)
- `ghost.material` beside the style: PLAIN, BONE, GLASS or EMBER, with GLASS letting the scene show through and the guide always drawn plain (#449, #450)
- The ghost hands' show look is on, BONES, PLAIN, at 50 %, and a new hands node starts from it; `tools/set_hands_look.py` sets the library's patches to it (a dry run unless `--apply`, which backs the library up first) (#459)
- The HANDS page's "setup ◀ ▶" strip is retired; a show that names a hands setup ignores it, and `hands.json` (the room's calibration) is untouched (#485)
- A **Hand mask** node (masks ▸) is the shape the tips of both thumbs and index fingers make on screen: wire a hands node in and its output into a cut's mask, tune `eye`, `grow`, `feather` and `invert`; with a hand missing it passes nothing and says why; not yet tried on a real sensor (#526)

### For developers

- Decks: the router's shared `Sources` (`routing_sources.py`) split from its per-deck evaluator, the rig's `SessionRegistry` beside each deck's `Registry`, and deck 2 drawn offscreen with `output.xfade` as the one mix pass — deck 2 runs empty until D5, so leave the fade at 0 (#346, #351, #359)
- Tests run `--dist load --max-worker-restart=4` locally and in CI, so a crash costs one test; the live lock keeps live tests apart within a run; `tools/sort_register.py` sorts the register (#347, #363)
- The golden tool frees its rig on its own GL context, so a stray free no longer fails a later test with `GL_INVALID_OPERATION` (#366)
- Decks D5: `deck.MetaController` with a `Pointer` per holder (`pointer.py`) and `docs/GLOSSARY.md`; three undo stacks, one per `Deck` and `MetaController.undo`, with `library.MetaMarks`; `MetaController.follow_fader` (on air by the crossfader's side), timed fades via `output.xfade_s` and `copy_on_air` — live in the app since D5d (#370, #373, #378, #380)
- `players.py` (`Players`, `Player`, `Duty`), and `Router.feeds` keeps a row quiet while its controller's pointer is on the other deck (#376)
- Node mode's saved form: an optional `node_mode` key on presets (`nodemode.py`, `Presets.node_mode`), no schema bump and no caller yet; `docs/plans/57-format-lane.md` lays out the format lane (#377)
- D5d: `hold.py` is deleted (`output.hold` / `.take` / `.drop`, `Deck.hold`, `Undo.checkpoint`), `meta.tick` runs first in `app.frame`, and `apc40.META_CONTROLS` reserves the meta controls on the first desk; `tools/drive_decks.py` drives the verbs in the real app (#380)
- The two layers made mechanical: `params.PER_DECK_META`, a third `part_of`, with `is_meta_id` / `is_session_id` / `is_per_deck_meta_id`, and `tests/test_layer_boundary.py` puts every param in one layer and every module on one side of the wall (#388); identifiers renamed to the signed glossary (`MetaRegistry`, `MetaTable`, preset → patch), with saved ids, files and panel words unchanged (#389)
- `playlist.py` (`Playlist`, `Entry`, `Playing.tick`), ticked last by `MetaController.tick`; `MetaController.crossfade(to, seconds=None)`; `tools/drive_playlist.py` (#392, #400)
- `.gitattributes` merges the four doc tails by union and `tests/test_doc_numbers.py` catches a number taken twice (#391); tests leave no `undo._hand` / `_loading` behind and a stuck undo stack fails fast (#394)
- Node mode: `node_desk.NodeDesk` derives rows from `LoadedPatch.node_mode` by `nodemode.fill` for desks and pads, ahead of saved rows, with a `NODE_MODE` cable kind and its own `…|node` bundle (#396, #397, #433)
- New shared-file stores beside `library.py`: `sharedfile.py`, `devicelist.py` (`devices/1`), `displays.py` (`displays/1`); `midiports.port_names()` never raises; `hotplug.py` and `pacing.py` with a hidden root window holding the GL context (#414, #418, #420, #424, #425)
- Saving `outputs.py`, `render.py` or `ghost.py` hot reloads again (slots moved to the cold `hot_slots.py`), and the slots rule imports in list order (#421, #427)
- `Param.__post_init__` makes every meta param non-modulatable (#409); `Project` is `Install` in code (`Library.install`, `DeckInstall`) (#436); `routing.layout_of` gives rows by pad model (#431)
- `tools/type_ratchet.py` fails a PR on a new pyright complaint against `tools/type_baseline.json` (#412); `docs/AUDIT-STRUCTURE-2026-10.md` records the structure audit (#413); `tools/wait_green.py`, re-measured test times (#403); `tools/poi_probe.py` replays a real Joy-Con tape (#410); the doc tails were restored and `tests/test_doc_numbers.py` checks more (#432)
- The `abs14` route op reads CC n + 32 as the LSB and rests between detents; `midi.heard_as` and `midi.LISTEN_S` drive the listening Learn, and `players.controllers_of` feeds its menu (#438); `Panel.graph_fit` switches GRAPH's fit off, as the canvas tests' rig does — restart after pulling (#439)
- `world.py`: `Pose` (a 4-vector and a quaternion pair), `World` with home ∘ offset per drawn object, and `bodies` / `joints` / `puppets` / `clip` registries, stepped in `app._step_world` at the poi's 960 Hz; `world.Joint` and the `grip.*` group build plan 60 on it (plans 59–62 in `docs/plans/`) (#441, #442, #443)
- dkit is a package, `hyperspace/dkit`, with its workbench and tests in `dev/` (`pytest hyperspace/dkit/dev`); `ui_kit.theme()` maps its tokens onto the panel's palette (#446)
- CI fans out: `tests.yml` runs lint and pyright beside four fast-tier shards split by `tools/ci_shard.py`, and a `sweep` tier (`pytest -m sweep`) runs in `sweeps.yml` only when its inputs change (#453)
- `hands_tape.py record --cues` keeps each pose's span in the tape and `--fps` thins it, with `tests/fixtures/hands/rig.json` a real take (#449, #450); the words guard allows "rig" again (#447)
- `ui_menu.Menu` describes a menu once and draws it with imgui (`draw_imgui`) or the kit (`draw_kit`), each action run after the draw; dkit's `menu.py` gains measured submenus placed by `place_sub` (#452); `routing.RETIRED_KEY_ROWS` drops retired factory key rows at load (#455)
- `app._install_quit_signals` handles SIGINT only — SIGTERM stays the kernel's — with a `QUIT_HARD_S` alarm behind the quit, and `tests/test_quit_signal.py` in the fast tier holds it (#456)
- Distortion lives in GLSL only: `_lib.glsl` gains `wave(shape, x)` and `pushed(uv, d, split)`; `docs/DISTORTION.md` explains the model and how to add one, and `tools/distort_demo.py` draws the demo video and contact sheet through the real passes (#458)
- `shapeframe.py` draws every shape through one provider (`Fixed`, `Scene`, `Fractal`), byte-identical for every non-fractal frame; `fractal_gl.py` instances a fractal's cells on the GPU; `tools/fractal_compare.py`, `tools/fractal_grab_demo.py` and `tools/fractal_bench.py` (#460)
- An effect file can hand its pass to Python with `// @hook <module>`: `mandel.py` holds Mandelbrot's float64 reference orbit, perturbation and tile pre-passes; `tools/mandel_bench.py` times it on the rig (#462)
- `previews.py` draws each effect's still and loop off the show's chain, `fx.reads_aux` decides the aux port and a `// @family` directive groups the picker; `tools/effect_previews.py` writes stills, GIFs and a contact sheet (#461); the tidy is `graphview.flow` and `graphview.sling`, tuned beside `BANDS` (#463)
- `ui_fields.Shape` / `shape_of` / `polarity` draw every fader, with `bipolar` / `unipolar` on a `@param` line and `// @pair` / `// @volume` directives (`fx.PadSpec`) for pads (#469); `Renderer.gpu_watch`, `PassTimer.watch` and `ui_graph.rank_costs` / `ease_costs` / `fold_owners` back the gpu cost chip (#470)
- `mandel.GENERATOR` and `graph.Effect.generates` let a hooked effect draw with no input, and `tools/mandel_bench.py --owner` runs the owner's cases (#471); `ui_fractal.py` and the optional `"fractal"` patch key (`loadable.FRACTAL_PIDS`, no schema bump) (#466); `ui_loadable.save_as_chip` (#467); `ghost.SHOW_LOOK` (#459)
- Plan 81: `fractal.centre`, `fractal.nearest`, `SETTLE_ON`, `MAX_PATH`, an optional `"frame"` in `Dive.to_json`, `Undo(beside=deck.DiveFrame)` and `Param._drift`; `tools/fractal_dive_demo.py` (#474)
- `graph.KeyNode`, `masks.KEY_FS` and `glsl.KEY_RAMP` key a node, listed in the graph section's optional `"keys"`; `screen` joins `graph.BLENDS` (#479); effect slots: `{"kind":"effect","file":"acid","slots":3}` and `acid.slot.k`, loadables `/12` (`graphmigrate.twelve`), fragments `patch/3` (#487)
- Fields: `graph.FIELD`, `// @makes field` / `// @takes <port> field`, `FieldEffect` and `FieldPicture`, the shared field pieces in `_lib.glsl` and `tools/fx_sweep.py` to prove a move byte for byte (#489); `shaders/fx/cellaction.glsl`, `tests/wavepatch.py` and `tests/blockspatch.py` (#490, #491)
- `loadable.retaper_note`, `node_desk.PAD_BUTTONS` and `Bindings.node_buttons` (#468); `library.Install.save_named` (#481); `library.strays` and `NO_LIBRARY` (#480); `tools/copy_patches.py` (#482); `hands` joins `library.RETIRED_MODULES` (#485); `OWNERS["camera"]` is `"shape"` and `_eye_owner` (#486); `publish.ask_ndi` / `take_ask` with `<home>/publish.here.json` (#476); `ui_media.intake` / `paste` (#477)
- `graph.unfed` and `graph.hungry_fields`, and `FxChain.field_range` for field thumbnails (#492); `tests/trippatch.py` (#493); `geometry.PLASTIC`, `_star_crossings` and an optional `geom()["corners"]` (#498)
- Vercel builds both web projects again: the ignore step now builds whenever it can't compare, after every production deploy had failed since 2026-11-03; the old web app's only address is `hyperspace-legacy.vercel.app` (#500, #515)
- `writes.py` (`Observed`, `ObservedDict`, `ObservedList`) marks param writes so `Undo.tick` fingerprints only a written frame, and `tests/conftest.py::undo_oracle` fails any change nothing marked; `hands/core.py` and `sequencer.py` may import `writes` (#506, #510); `imgui_gl.ControlRenderer` draws the panel in C++, with `tests/test_ui_on_change.py` on its memos (#502); `draw.icon(kept=, slot=)` (#512)
- `graph.runs_unfed` is the one rule for running with no input, `graph.hungry` replaces `hungry_fields`, and `graph.FED_BY_NOTHING` (#501); a wired knob's pass gets its own program reading `knob_at`, `graphview.knob_pin`, and an optional `"depth"` on a wire (#497); `graphmigrate.hue_turns` / `retire_hue_cycle`, with `huecycle.glsl` kept in `shaders/fx/retired/` as the oracle (#509)
- `ui_graph.Sketch` and `FAR_PX` (#507); `outputs.THUMB_HZ` and `PreviewTextures.due` (#508); `ui_graph.cost_badge_rect` (#496); `kinect.py` (libfreenect through ctypes, `KinectDevice.request`, a frozen `Telemetry`) and `ui_kinect.py` (#503, #513); `view.DelayState`, `graph.delay_due`, `params.declare_delays` and `DELAY_GROUP` (#514)
- Plan 90 is built: `stack.DelayStack` (a half-float texture array, made only when read, 1 GiB cap), `graph.STACK` / `fx.STACK` and `// @takes stack stack` (#519); `glsl.KEY_SHAPE` shared by Key and Matte (#520); `Delay.read_as_stack` and `render._draw_cover` (#521); `graphmigrate.lookbacks` / `dreams` / `master_switch` and `patches._retire_lookbacks` / `_retire_dreams`, with `Lookback`, `History`, `EchoNode`, `DreamNode`, `Dreamer` and the `dream.*` params deleted (#522, #523); `shaders/fx/dream.glsl` with `// @hook dream` and `dreamhook.py` (#523); `tests/test_time_displace_488.py` proves #488's shader equals Line → `read.at` (#524)
- `graph.CloudAt`, `params.declare_clouds` and loadables `/13` (`graphmigrate.thirteen`), with the standing cloud wire and `Graph.clouds` gone (#525); `graph.HandMaskAt`, `hand_polygon` and `masks.POLYGON_FS` (#526); `graph.BackdropAt`, `NUMBERED_FRAME_KINDS` and `entry_declares`, with the conflict sheet's replace rows removed (#527); `graph.SceneAt`, `render.ScenePass` and `Renderer.pose_shape` / `draw_posed` (#528); plan 94, a body skeleton from the Kinect, is written (#529)
- The test corpus is cut (10,046 → about 8,200 tests), `tests/built.py` builds patches and shows in code, and 64 golden frames are recorded for the eight fixtures (#533, #535); `tools/suite_audit.py` and the test-audit workflow judge every test against its architecture part (#532, #536); comments lose plan references, with `CLAUDE.md` and `docs/DEBT.md` (#530); full-suite fixes for Linux and Mac GL, `fractal_gl.probe` binding its own framebuffer (#531, #534)
- Live schema and wired-frame helpers move into `schema.py` and `framewords.py`, and all migration code moves out of `hyperspace/` into `tools/migration/`, held by `tests/test_migration_boundary.py` (#537, #539); `shaders/fx/octaves.glsl` adds Octaves (#542); the test audit report covers all 15 parts (`docs/TEST-AUDIT-2026-11.md`), and `tools/suite_audit.py` + `.claude/workflows/test-rebuild.js` add the suite-rebuild workflow with `tools/ci_shard.py` finding subfolder tests (#540, #541); plan 95, the DAW plugin spike, is written (#538)
- The test suite is rebuilt into per-part folders (`tests/<part>/`, shared helpers in `tests/support/`, no test importing another and no tool importing a test), and `sweeps.yml` now runs `pytest -m "slow and not live"` as a merge gate alongside `tests.yml` with `tools/wait_green.py` waiting for both (#543, #544)
- Projection surfaces: `surfaces.py` (homography, `Slice`, `Grid` spline/linear warp, `unbend`, `surfaces/3` with `sharedfile.backup`), `surfacelist.py`, `ui_surface.py` and `outputs.py` (`Presenter` step 6 with `SURFACE_FS` / `MESH_FS` / `SLICE_FS` / `TESTCARD_FS`) (#545, #546, #547)
- Kinect body and crops: `skeleton.py` and `bodytrack.py` (`BodyTracker` worker process), `graph.BodyMaskAt`, `params.declare_bodymasks`, `tools/kinect_profile.py` / `kinect_record.py` / `body_replay.py`, and `crops.py` (`crops.limits` / `cut` / `keep`, `graph.CloudAt.crop`, `app.on_air_crops`) (#548, #549)
- `ui_palette.py` draws Palette's views, writing bases through `ui_fields._write_norm` + `undo.by_hand`, and `pinch.natural()` reports macOS natural scrolling (#550, #551); `Menu.search` and `menu.SEARCH_ROWS` make a searchable menu, with `ui_graph.ADD_KEY` (#554); `LoadedPatch.default()` lands the `hypercube` look (#560); `ui_switcher.split` and `SHOWN` (#562)
- The patch dialogs use `portable_file_dialogs`, and ImFileDialog with its `ctypes` loader and texture scrub is gone (#553); the deck row's ids are `graph.duplicate`, `.save_as` and `.save_to` (#564); `multitouch.py` reads the private `MultitouchSupport.framework` (`DEBT: private-multitouch`) (#561); `tests/host/test_leaving.py` holds that ⌘Q runs the loop's teardown (#555)
- The world model's id rule and one node-state store: `view.ID_RULE_KINDS`, `view.node_name`, `ViewState.nodes`, `view.EffectState`, `ghost.GhostState` and `view.ShapeState` with its placement as a `world.Pose` (#604, #605, #606, #608, #612)
- What is plugged in is called the environment (a DECISIONS row), and plan 99 designs analyzers as environment devices (#565, #566); `audio.Bus`, `devices.AudioInDevice` / `AnalyzerDevice`, `analyzer_pool.Pool`, `deck.DeviceStacks`, `interfaces.py` and `tools/interface_groups.py --library` (#590, #591, #592, #593, #594, #595)
- Every old-form reader moves into `tools/migration/` (`oldsection.py`, `bindings.py`, `machine.py`, `leftovers.py`), and the app keeps only today's (#597, #598, #599, #600, #602, #607); `desk_shape.py` keeps heard desk shapes in `<home>/desk-shapes.json` (#570)
- Mandelbrot's clock sweep gets its own 480 s timeout (#609), and `.gitignore` covers `hyperspace-python/.claude/` (#567)

## v1.2 — 2026-11-02

### Graph

- Any picture node can be dropped on a cable to splice it in — composite, switch, delay, resize, dream, look-back, cut, segment, backdrop, the faces pattern, a media channel — not just effects (#307)
- Dropping a composite or switch on a cable asks which inlet takes it (under / over, in1 … in8); the others stay open (#307)
- A channel dropped on a cable feeds that port instead; the old source keeps its other cables and the line says if it now feeds nothing (#307)
- ⌘-drag lifts a wired node of any kind out of its chain and onto a cable, closing the gap behind it (#307)
- Right-click a cable → "insert ▸" offers every picture kind, not just effects (#307)
- A node that can't go on a cable says why, and only the cables that could take it dim while you drag (#307)
- Cable drag targets stay finger-sized at any zoom — at least 22 px on screen — and the drop onto a cable reaches as far zoomed out as zoomed in (#300)
- Media channels a–h are in the add menu (media ▸ channel), and the preset-only view always shows all eight, wired or not (#303)
- A node you just added is never hidden by the preset-only view, and an LFO feeding a modifier feeding a param is drawn too (#303)
- Right-click a picture cable → starters ▸ feedback splices in a trail loop (composite laid over, a one-frame delay, the new `fade` effect at 0.75); a picture node's menu has "add feedback after" too — one undo step, as many loops as you like (#319)
- Groups behave: ungrouping no longer hands the old number to the next group, a deleted node leaves its group at once, and undoing the delete puts it back in (#321)

### Media

- The GRAPH canvas is a live source: MEDIA → Live → `panel:graph`, put it in a channel and wire it anywhere a picture goes — the projector, or the backdrop behind the canvas for a loop; off the page it holds 1 s, then reads black (#313)
- Videos can play their sound: each channel has an `audio` toggle and a gain slider (off, then −30 … +6 dB) on MEDIA, mixed into one output that follows the transport; SYSTEM shows a `media sound` line; an occasional click at rate 1 is expected for now (#316, #324, #329)
- The segment node no longer leaks memory — two segment nodes over a long set had grown the app to 140 GB and frozen the Mac (#310)

### Gamepad

- The DualSense Edge works over USB and Bluetooth: touchpad, back and Fn buttons, motion, light bar, rumble, trigger resistance, player lights — new `touch:` and `motion:` sources and `<role>:0`–`8` output ports, all in Learn pad (#306)
- Any controller can fill any role: a gamepad entry's `controller =` takes `any`, a model (`edge`, `dualsense`, `xbox`, `x360`), a family (`sony`, `xbox`) or a USB id (#306)
- The Joy-Con (L or R) connects over Bluetooth, one per role, with its six-axis sensor, stick drift calibrated, HD rumble and player lights (`controller = "joycon-l"`) (#315)
- The pad window has four views — Map, Faithful, Lanes, Cockpit — picked with Pad view on SYSTEM or by clicking the view's name in the pad window's header (#312, #315)
- Experiment: the Joy-Con as a 4D totem — its gyro turns the shape's rotation planes, X / Y / B swing one into W, A resets, tilt pans; switch it on with "totem off" in the pad window's header or `[totem] on = true` (#330, #335)

### Routes

- Every new route lands with the `smooth` spring feel (0.5 s, no bounce) instead of raw; envelope routes keep auto, and saved routes are unchanged (#301)
- A band routed to a param now lands as a gentle push about its base (`LANE_DEPTH` 0.12) instead of taking the param over; an LFO lands as a push (0.25) too; toggles and menus still follow the source (#305)

### Effects

- Calmer shipped defaults — effect speeds about a quarter, amounts about a third, LFO depth 1.0 → 0.5 — so turning an effect on is no longer jarring; presets that set their own values look the same (#304)
- Fine control at the low end: every effect's `speed` and fourteen amounts are on new tapers, so 0.05× and 5 % are a few knob steps instead of under one; saved routes onto them are converted at load and reach the same values (#322)
- A knob turned an hour into a set no longer throws the picture somewhere else — warp's drift and scale, tripcolour's pulse, RINGS' colour and the field's and media path's rates now change speed without a jump (#325, #326, #328)

### For developers

- The panel publishes the GRAPH page's selected node (`Panel.graph_selected`, `select_graph_node`, `graph_selected_params`) — groundwork for a controller node mode; restart, don't hot reload (#302)
- `tools/calm_lanes.py` holds every preset's band routes to the new depth, as springs; `tools/retaper_routes.py --write` rewrites a library for the new tapers — run it before the next show (#311, #322)
- One `Deck` bundle built by `Deck.build` (`Host.deck`, `Panel.deck`), no behaviour change — the first step of plan 44's decks; restart, don't hot reload (#327)
- A hung test fails by name instead of stalling the run, and live-device tests take turns across processes (#331)
- The panel driver's Ctrl is the key imgui reads as Ctrl, so it types on a Mac (#309)

## v1.1 — 2026-10-30

### Panel

- The panel's fonts ship inside the app — Inter for words, JetBrains Mono for numbers — so every machine draws the same text (#297)

### Renderer

- Effects and the cut read their own pixel exactly — a 1:1 read that landed a step off on ~0.7% of pixels now copies byte for byte (#296)

### For developers

- CI on every PR and push to `main`: ruff + the fast test tier on Linux, ~3.5 min, green off the Mac (#286)
- Vercel deploys `main` only — PR previews are gone; a manual `vercel deploy` still makes one (#294)
- Cloud sessions set themselves up like CI, and a script can drive the app's panel by control id with no person at the rig (#295)

## v1 — 2026-10-29

### Graph

- Drop a node onto a wire to splice it into the chain — the wire it will land on glows gold while you drag, everything else dims, and the pointer says what letting go will do (#292)
- ⌘-drag moves an effect that's already wired; its old chain closes over the gap, one undo step (#292)
- Deleting a modifier now bridges the chain — `LFO → Smooth → size` becomes `LFO → size` instead of a dead cable (#292)
- Delete / ⌫ removes the selected node or cable whenever the canvas is focused — a Mac's delete key finally works (#285)
- Option-drag box-selects cables — now said on the page (#292)
- Selecting the Shape node shows a live white wireframe of just the shape at the top of its side panel; it costs nothing when not shown (#283)

### Gamepad

- Preset walk moved to a 0.6 s hold on d-pad ◀/▶ — brushing past them no longer throws away the live look (#284)
- B now toggles points, X toggles screen strokes, BACK taps tempo (#284)
- Existing bindings files migrate themselves with a backup; anything you remapped by hand is left alone (#284)

### Feel

- Springs are set by duration and bounce (Apple's model) instead of frequency and damping — named feels: snappy, smooth, bouncy, wobbly, lazy (#289)
- Every feel now shows two plots: the curve of what the setting does, plus the last few seconds of the live signal (#289)
- The spring preset picker draws each option's curve on one shared axis so you can compare before picking (#289)
- Old shows convert on open and back themselves up first — restart, don't hot reload, to pick this up (#289)

### For developers

- The screenshot tools render the real frame again instead of black (#288)
- Vercel skips a deploy when the project's folder didn't change — Python-only PRs stop burning the daily quota (#290)
- New `REVIEW.md` + `/deep-review` skill: the checklist that caught a saved-show data-loss bug before merge, now runnable on every PR (#291)
