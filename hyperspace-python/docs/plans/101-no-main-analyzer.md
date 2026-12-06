# Plan 101 — no main analyzer

**A plan, not a build.** Asked for, in the owner's words:

> You're not allowed to have a special singleton instance. Any preset or any
> patch that uses the app's main analyzer should be migrated to a
> single-instance analyzer that has whatever preset. We did not add
> instanced analyzers only to have both concepts live on. The main analyzer
> was insolvent; it needs to go away.

and:

> There should be no analyzer shortcut in the pane menu. The one canonical
> way to open and view an analyzer is to click that analyzer's node on the
> graph.

## 1. What goes

- `AudioEngine.chain`, the one unprefixed `Analyzer`, and `Control`'s tie to it.
- The bare names: `lane:N`, `lane:*`, `band.N.*`, `master.gain/dyn/trim`,
  `u_levels`, `params.is_main_band_id`, `devices.main_analyzer`.
- GRAPH's special `analyzer` node (`graphview.ANALYZER`) and its `bands (n)` pane.
- The ANALYZER page: `"analyzer"` in `ui.PAGE_KEYS` and `META_SECTIONS`,
  `ui_bands.section`, and any pane-menu chip that opens it.
- DECISIONS row "The main analyzer is today's" (pending the owner since
  plan 99): replaced by the ruling above.

## 2. What replaces it

Nothing special. An analyzer is a device node, `kind = "analyzer"`, made like
any other. A fresh home gets **one ordinary analyzer** from the default
device plan, id `analyzer`, listening to the audio source AUDIO already
picks (mic, file or mix). It can be renamed, deleted, retaken from a preset
and joined by others. Its lanes are `lane@analyzer:N`, its settings
`band.analyzer.N.*`, its drive/dyn/trim `band.analyzer.gain|dyn|trim`.

The mic/file/mix source stays a *bus* an analyzer's `source` names; it is
not an analyzer.

Its editor is its node's selection view (`ui_analyzers.body`), which already
has the picker, meters, drive, dynamics, trim and the band strip. The pane
menu lists no analyzer; GRAPH is the way in.

## 3. Migration (tools/migration, no runtime compatibility)

1. Rewrite `lane:N` → `lane@analyzer:N`, `lane:*` → `lane@analyzer:*`,
   `band.N.…` → `band.analyzer.N.…`, `master.gain|dyn|trim` →
   `band.analyzer.gain|dyn|trim` in: shipped `loadable/*`, `patches/*`,
   `patches/band/*` presets, saved shows, `bindings.json` rows, the bridge's
   `lane:*`, APC40 shift-fader rows.
2. A show or patch that used the bare names and has no analyzer device gets
   the default one added to its device list.
3. Presets in `patches/band/` apply to any analyzer by id; none is "the
   main one's".

## 4. Order of work

1. **Default device.** The device plan adds `analyzer`; nothing reads the
   bare chain differently yet. Tests: a fresh home has it.
2. **Migration + shipped data** (≈41 JSON files, 30 with `"lane:`), the tool,
   its tests.
3. **Retarget readers**: `Control`, `learn`, `routing_sources`,
   `bridge`, `seq_page`, `ui_pattern`, `ui_routing`, `deck`, `app` from the
   chain to the analyzer pool by id.
4. **Delete** `AudioEngine.chain`, the bare params, the ANALYZER page and
   chip, the GRAPH special node. The pool already steps devices, so the
   frame step "then the main analyzer" goes.
5. **Docs**: ARCHITECTURE (rows 52, 164, 1820), DECISIONS (212, 877),
   DEBT; `prose_audit` ratchet lower, never higher.

Tests lean hardest on step 3: about 575 `"lane:` and 204 `band.N` mentions
in `tests/`, most of them mechanical renames, the rest fixtures that build
`AudioEngine().chain` directly (68) and must build an analyzer by id.

## 5. Open points

- The APC40's shift faders and `u_levels` need an analyzer to point at when
  there are several. Proposal: the analyzer with the lowest id, shown in the
  device's own settings as "controls: this one".
- The band rig (`bandrig.py`) is unaffected; it already uses ids only.
