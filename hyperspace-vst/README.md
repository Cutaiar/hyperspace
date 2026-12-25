# Hyperspace in a DAW

A plugin (VST3; AU too on a Mac) that lets a DAW automate Hyperspace. It is an
audio effect that passes its sound through untouched, so it sits on any track.
The visuals are drawn by Hyperspace itself, running beside the DAW on the same
Mac; the plugin talks to it over the control API and draws no picture.

## Using it

1. Start Hyperspace, then put **Hyperspace** on a track.
2. Click an empty slot and choose a param, or on Hyperspace's panel arm a Learn
   on a param and move an empty slot.
3. Automate the slot in the DAW like any plugin knob.

### Slots

The DAW always sees the same 33 parameters: **Slot 1** to **Slot 32**, and
**Patch**. They never come or go, so nothing recorded is ever orphaned. What a
slot moves is part of the patch, and its name follows it.

A slot can move whatever a Hyperspace route can: any modulatable param of the
patch (a number, a switch, a choice, a trigger). It cannot move the meta
controller's own (output dim, crossfade, tempo, the desk), nor a param something
else in the patch already moves (an LFO, a hand), which the list says beside it.

### Switching patches

The project keeps **its own copies** of the patches it uses, listed on the left.
Load a patch on Hyperspace's panel and press **Add this patch**; mapping or
moving a slot in a patch adds it too. The **Patch** parameter switches between
them, so switches are automated like anything else. Clicking one sets it.

- **A patch loads as it was made.** A slot moves its param in a patch only once
  the DAW has moved that slot *in that patch*. Come back to a patch and the
  slots it had are at the DAW's values again.
- **Slots stay on their params.** A patch added to the project gets the slots of
  the one before it, wherever it has the same params free. After that each patch
  has its own mapping.
- **Edits are kept.** What you change on the panel reaches the project's copy
  within a second or two, and is saved with the project. The library's file is
  never written.
- **Numbers don't move.** Taking a patch out leaves its number empty, so
  automation of **Patch** still means what it did.
- Loading a patch on the panel, one of the project's names too, leaves the
  project's copies alone.

Reopening the project loads its last patch, with its slots and values. This
replaces what Hyperspace is showing (one undo on the panel brings that back).

### Tempo

With **Send tempo** on (bottom right, on unless you turn it off), Hyperspace's
clock takes the project's tempo and time signature, and while the DAW plays,
its beat and bar, so bar 1 needs no trigger. Press Hyperspace's trigger to pick
which bar a longer pattern starts on. Unlink from Rekordbox first: a link wins.
While the DAW is not processing the plugin, Hyperspace's clock runs free. If
yours stops processing idle plugins (FL Studio's **Smart disable**), turn that
off for Hyperspace, or tempo changes made while stopped are not seen.

### The window

- **Drag a slot's dial**, or click its switch, to move it. Hold Shift for small moves.
- **Click a slot's name** to change what it moves. Params are listed under their
  nodes, then the LFOs, envelopes and the rest; click one to open it, or type to
  search them all. The buttons above clear the slot, or go back to the patch's own
  value until the DAW moves the slot again.
- **Right-click a slot, or the list of patches,** for the DAW's own menu for that
  parameter (automation, linking a controller). Where the DAW offers a plugin
  none, and in the AU, a right click on a slot opens the list of params instead.
- **The cross on a patch**, clicked twice, takes it out of the project.

### Limits

- One plugin drives Hyperspace at a time. A second says so and offers **Use this
  one**; nothing changes until it is pressed, or the first goes. The one that
  takes over loads its own project's patch.
- Real time only: an offline bounce renders no visuals, and moves none.
- The DAW's sound is not sent to Hyperspace.
- Automation of a flat line that never moves is not seen as a move: nudge the
  slot's dial, or give the clip a first point at another value.

## Building

CMake 3.22 and a C++20 compiler (Xcode's on a Mac). JUCE and libzmq are fetched
at pinned commits. `HYPERSPACE_INSTALL` copies the result into your plugin
folders, and `HYPERSPACE_RIG=OFF` leaves out the program the tests drive. From
the repository's root:

```bash
cmake -S hyperspace-vst -B build/vst -DCMAKE_BUILD_TYPE=Release -DHYPERSPACE_INSTALL=ON -DHYPERSPACE_RIG=OFF
```

```bash
cmake --build build/vst --config Release --parallel
```

Then have the DAW rescan its plugins.

JUCE is used under the AGPLv3; giving the plugin to anyone else means meeting
that licence or buying JUCE's.

## Installing a built one

Each run of the `vst` workflow on GitHub has a `hyperspace-vst-macos` artifact.
Unzip it, then:

```bash
mkdir -p ~/Library/Audio/Plug-Ins/VST3 && cp -R Hyperspace.vst3 ~/Library/Audio/Plug-Ins/VST3/
```

It is signed ad hoc, not notarised, so a downloaded copy has to be let through:

```bash
xattr -dr com.apple.quarantine ~/Library/Audio/Plug-Ins/VST3/Hyperspace.vst3
```

Then have the DAW rescan its plugins.

## How it is put together

| File | What it is |
|---|---|
| `src/PatchSet` | the project's patches and what each slot moves in them, as text and back; no engine, no window |
| `src/EngineLink` | the session with Hyperspace on its own thread: the slots fed as lanes, routes made, patches taken out and handed in |
| `src/Processor` | the DAW's side: the fixed parameters, the project's state |
| `src/Editor` | the window, drawn from one copied `View` |
| `tests/rig.cpp` | the processor and window driven by lines on stdin |
| `tests/test_plugin.py` | the rig against a real Hyperspace engine, checked on the engine's own params |

The audio thread only stores numbers in atomics. The protocol is in
[`plugin-needs.md`](../hyperspace-python/docs/plans/assets/104-engine-boundary/plugin-needs.md);
`HYPERSPACE_CONTROL` names another folder to look for the engine in.

To run the tests, build with `-DHYPERSPACE_RIG=ON`, then from `hyperspace-python/`:

```bash
HSVST_RIG=../build/vst/hsvst_rig_artefacts/Release/hsvst_rig uv run pytest ../hyperspace-vst/tests -c pyproject.toml
```
