# world: rebuilt test layout

**Before:** 77 test functions in 2 files (`tests/test_world.py` 36, `tests/test_grip.py` 41).
Verdicts: 69 keep, 0 rewrite, 8 cut.

**After:** 59 tests in 11 files under `tests/world/`. 47 are moved as they are, 11 are merges of 2 kept tests each (47 + 22 = 69 kept tests placed), and 1 is new. 4 are in the slow tier (three GPU frame tests and one spring-settling test that takes over a second). The other 55 are fast.

```
tests/world/
  test_poses.py                    5   pose and quaternion maths            world.3, .4 (.1)
  test_drawing.py                  7   home x offset as drawn; no offset    world.1, .3, .5
                                       draws the same bytes (3 slow, GPU)
  test_objects_and_registries.py   5   default world, registry rules,       world.2, .6, .18, .20
                                       hot reload, import boundary
  test_fractal_crossing.py         1   to_space / to_object (NEW)           world.19
  test_hands.py                    4   palms -> hand objects, velocity,     world.7
                                       spin the short way
  test_physics_step.py             7   fixed step, stall, coasting under    world.8, .9, .13, .16
                                       drag, spin ceiling, NaN guard
  test_rigid_body.py               7   precession, angular momentum,        world.14
                                       shaped inertia, skater
  test_holding.py                  9   capture without a jump, weld,        world.10, .11
                                       springs, letting go (1 slow)
  test_box.py                      3   drawn centre stays whole on screen   world.12
  test_home_and_reset.py           5   homing, grip off, new look,          world.15, .17, .22, .23
                                       world.reset
  test_grip_params_and_lanes.py    6   grip.* params, host wiring,          world.21, .24-.27
                                       clutch addresses, grip:* lanes
```

## What each file proves

- **test_poses.py**: poses compose, invert and apply consistently. Equal quaternions give the 3D turn and leave w alone. rotation4 is orthonormal and agrees with ql v conj(qr). rot3 and quat_of round-trip.
- **test_drawing.py**: the shape's home comes from zoom and pan, with y pointing up. What gets drawn is home times offset, and a turned offset turns the shape about its own centre, including the 3D depth cue. With no offset, the model matrix is exactly the old one and every frame is byte-identical. An x/y offset is the same as a pan.
- **test_objects_and_registries.py**: the default world holds the shape and two puppeted hands, with no bodies. Registries refuse an unknown id, a duplicate or a bad kind. remove clears an object from every registry. A hot reload re-classes every live world object. world.py imports nothing from the package, and grip.py imports only world and writes.
- **test_fractal_crossing.py** (new): crossing into a fractal and back moves nothing drawn. The body comes out unboxed with even inertia, and a held joint keeps hold of the same point.
- **test_hands.py**: a palm on a tape lands where the ghost puts it, in both mirror settings. A lost hand keeps its last home and comes back with zero velocity. Spin is read frame to frame, the short way across a quaternion sign flip. No tracker means no palms.
- **test_physics_step.py**: the step is the poi's, one second ends in the same place at any frame rate, and a stall runs MAX_STEPS and drops the rest. A let-go shape coasts down at the drag's closed-form rate, whether the drag is set on the body or through grip.drag. Quaternions stay unit. Spin is capped at MAX_SPIN. A NaN sends the shape home and is reported once.
- **test_rigid_body.py**: a symmetric body precesses at the analytic rate, and an even inertia adds no gyroscopic term. Angular momentum is conserved. The palm line shapes the inertia within a clamp, and the shaped inertia locks in when its clutch opens. With the skater on, angular momentum is kept as the inertia changes; with it off, the spin is kept. A large inertia change is spread over several frames.
- **test_holding.py**: closing the clutch moves nothing on that frame. A welded shape is hand times the captured pose and carries the hand's velocity, so a throw flies on. A turning hand swings the shape round it. Losing the hand or changing hands lets go. The same weld holds end to end through a tape. spring_of's curve is checked, and the loose spring's step response and 90 degree pitch settling are checked against closed form.
- **test_box.py**: the drawn centre stops at the inset edge while the physics runs on, a parked shape stays whole on screen at its zoom, and a home outside the box is not pulled in.
- **test_home_and_reset.py**: with the grip off, the shape springs home to an exact identity and then leaves the registries. Off at home, nothing steps. A grip.on write or a deck switch sends the shape home unless a grab takes it on the way. reset sets every offset back to identity, stills the body, evens its inertia and lets go. world.reset is one shared meta trigger.
- **test_grip_params_and_lanes.py**: the nine grip.* params are registered once in the grip patch group, bound to GripState and off by default, including in the headless app. The clutches default to the chosen hand's grabs. The host sets the grip on the world before the frame. A clutch address reads closed only from a live lane at 0.5 or more; NaN, unknown, no router and pad: all read open. The grip:* lanes report held, flying, speed and spin, and reach a router by name to gate rows.

## Merges (11)

| New test | Built from |
|---|---|
| poses: 4D turn is orthonormal and agrees with ql v qr-bar | orthonormal/det-1 + Hamilton-product agreement |
| drawing: turned offset turns each vertex about the centre | vertex projection + turned_depth depth-cue test (from test_grip.py) |
| objects: world and grip import only what they may | the two AST import tests |
| hands: spin read frame to frame the short way | puppet spin + sign-flip spin |
| physics: let-go shape coasts at the drag's closed form | world free-body decay + grip release coast |
| rigid body: skater keeps L, off keeps spin | skater on + skater off |
| holding: welded follows hand with hand's velocity | weld pose + weld velocity |
| home: every new look sends the shape home | grip.on write + deck switch |
| home: reset puts offsets home, stills, lets go | World.reset identity test + grip reset/inertia test |
| grip: params registered once and off | params test + headless make_app |
| grip: clutch address closed only by a live lane at 0.5 | lane_closed gate + pad: button |

Each kept test's exact origin is in world.json.

## Gaps

None are left open. **world.19** (crossing into a fractal: to_space, to_object, _retake), severity 2, had no test at all in either file. It gets one new test in test_fractal_crossing.py.

## Cuts (8), by reason

- **dead (5)**: these tests exercise maths that nothing in the app calls, or no longer exist. Examples: `test_log_and_exp_round_trip`, `test_slerp_runs_from_one_pose_to_the_other_the_short_way`, `test_the_4d_inversion_survives_log_and_exp` (Pose.log, exp and slerp are in the spec's not_outcomes), and `test_renormalize_makes_both_quaternions_unit_again` (no caller). The fifth, `test_each_deck_has_its_own_grip_and_a_patch_without_one_loads_it_off`, is no longer in test_grip.py; the unit file is stale on it.
- **duplicate (1)**: `test_a_hot_reload_reclasses_each_decks_grip`. The re-classing is covered by `test_a_hot_reload_reclasses_the_live_world`, and the deck's swap list belongs to the deck tests.
- **detail (1)**: `test_fit_and_the_3d_lattices_take_no_offset` pins a limitation of the renderer's field path that no outcome asks for.
- **history (1)**: `test_the_world_check_patches_load_whole_and_stand_still` replays old hand checks 659-660 and asserts view and ghost params that other parts own.
