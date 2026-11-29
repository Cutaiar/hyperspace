# DAW plugin (spike)

Hyperspace as a plugin in a DAW: the real control panel in the plugin's
window, params exposed to the host. A spike, not part of the app. What it
asks and the order it is built in: `hyperspace-python/docs/plans/95-daw-plugin-spike.md`.

## `probe/`: what a host lets a plugin window receive

A JUCE VST3 audio effect that passes its audio through. Its window has a
text field, a slider on its one parameter (`Slot 1`) and a log of every
key, modifier, focus, mouse and wheel event it gets; the log is also
appended to `~/Library/Logs/HyperspaceProbe.log`.

Build on the Mac (Xcode's command line tools and CMake ≥ 3.22; the first
configure fetches JUCE):

```bash
cd prototypes/daw-plugin/probe
cmake -B build -G Xcode
cmake --build build --config Release --target HyperspaceProbe_VST3
```

The build copies `Hyperspace Probe.vst3` to `~/Library/Audio/Plug-Ins/VST3/`.
In FL Studio: *Options ▸ Manage plugins ▸ Find plugins*, then add it to a
mixer insert as an effect.

## The panel's other end

`hyperspace-python/tools/remote_panel_viewer.py` is the plugin editor's
stand-in in Python: it shows a `--remote-panel` app's panel and sends it
this window's input (`hyperspace-python/hyperspace/remote_panel.py` has the
frame file and the socket's messages).
