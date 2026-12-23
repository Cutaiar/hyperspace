# Plan 116 progress

**At:** B1 (#846 at 71659bbe): M1a, M1b, checks 1–4 and M1c's patch sweep done. Left: M1c's heavy-patch soak, undo, relaunch; check 6 (hitchtrace idle/busy). Then B2.

## Devices missing for this run
Kinect, external camera, desk, hands (Ultraleap). NDI is software only. The MacBook's
built-in camera stands in for cameras.

## Tools missing
- No passwordless `sudo`: plan 115 §12 step 5 (py-spy) needs the owner to run it.
- No Xcode (`xctrace`): Instruments' Metal System Trace (plan 113 H4).

## Skipped: no device

## Done
- §2 checked (power, Rust, CMake, Camera/Accessibility/Screen Recording, #883's tables).

## Owner's ruling during the run
Judge the panel on whether it is usable and leaves the engine's rendering unblocked; millisecond lines are data.

## Privacy
The repository is public: library patch names are written as `p001`…, the home folder as `~`.
