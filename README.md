# Hyperspace

A real-time 4D polytope visualizer. 110 shapes (the 5-cell to the 600-cell and
some forty more 4-polytopes from the grand antiprism to the star polychora, the
Clifford torus, eight surfaces from
the Heart to a Klein bottle, a catalog of 3D solids,
stars, compounds, mathematical toys and multi-shape scenes, and a vector
logo drawn flat and as capsules, and eight fractals), rotating through six planes, with each plane driven by a
frequency band of whatever audio is playing.

## The project is `hyperspace-python/`

**[`hyperspace-python/`](hyperspace-python/) is Hyperspace.** It is what to
install, build and run, and where app work happens. Start with
[its README](hyperspace-python/README.md): it has a prompt to paste into a
coding agent that sets up an Apple Silicon Mac and starts the app. Then
[`docs/SETUP.md`](hyperspace-python/docs/SETUP.md) for the hardware and
[`docs/ARCHITECTURE.md`](hyperspace-python/docs/ARCHITECTURE.md) for the design.

## Everything else: not the app

The other folders are an old version, pages for sharing the project, a
launcher and sketches. None is part of the app or needed to install, build or
run it. Leave them alone unless a task names one.

- **[`hyperspace-web/`](hyperspace-web/)** — the original single-file HTML
  version. No longer under active development, kept for reference and as the
  test oracle for the Python renderer. Live at
  <https://hyperspace-legacy.vercel.app>.

- **[`hyperspace-contact/`](hyperspace-contact/)** — a one-page link tree to
  share the project: our Instagram handles and a QR code back to the page. Live
  at <https://hyperspace.cutaiar.io>.

- **[`hyperspace-ios-widget/`](hyperspace-ios-widget/)** — an iOS Home Screen
  widget (a [Scriptable](https://scriptable.app) script) showing the same QR
  code.

- **[`hyperspace-raycast/`](hyperspace-raycast/)** — a [Raycast](https://raycast.com)
  script command that starts the app, on the rig or on a laptop, in one
  command from the launcher.

- **[`hyperspace-vst/`](hyperspace-vst/)** — a VST3 (and Audio Unit) plugin
  that automates a patch's settings, and which patch is on, from a DAW's
  timeline.

- **[`prototypes/edge-lab/`](prototypes/edge-lab/)** — a browser lab for the
  DualSense Edge: Chrome reads it over USB or Bluetooth through
  WebHID — every control live, three readouts, the touchpad / shake /
  feedback ideas, and the hardware checks — with a simulator when no pad
  is connected. Not part of the app.

- **[`prototypes/subjects/`](prototypes/subjects/)** — a browser sketch of a
  vector logo as the subject (the Wispr Flow mark), flat or as 3D capsules,
  under a set of materials. Not part of the app; its shapes are, as the
  Flow mark and Flow capsules.

- **[`prototypes/dashboard/`](prototypes/dashboard/)** — a sketch of a
  control surface built from [shadcn/ui](https://ui.shadcn.com) components
  (Vite + React + Tailwind), reading the real shape catalog and band
  routing. A look at that component library, not a proposed UI. Not part
  of the app.
- **[`prototypes/qr-dither/`](prototypes/qr-dither/)** — a tesseract drawn in
  the data of a QR code rather than over one, foldable through 4D with the
  code re-solved every update (0.2 ms a solve) and always scanning to
  `hyperspace.cutaiar.io`. Reed-Solomon is linear, so the picture is the
  payload. Not part of the app.
