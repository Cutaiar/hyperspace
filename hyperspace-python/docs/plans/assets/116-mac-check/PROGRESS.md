# Plan 116 progress

**At:** B1, B2, B4 (tests), B5 done. Next: B7 (#900). Left: plan 115 step 4 on #874 and B4's window check, both need an unlocked screen.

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

## Owner's trim (during the run)
Keep B2, B5, B4's golden frames and window check. Drop B3 and B6. Engine runs under different
scenarios use a set of 30 representative patches, not the whole bank; slow outlier patches are
dealt with separately. Follow-up, outside this run: stress patches built on purpose.
