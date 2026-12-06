# The analyzer's presets

Eleven band presets: each tunes an analyzer's bands, layout included, and
names no analyzer — it lands on whichever one opens it. They are not part of
the app; copy them into the library's `patches/band/`, where an analyzer's
pane on GRAPH lists them and the APC40's clip rows 2–3 (under SHIFT) open the
first eleven of that list on the analyzer the desk controls (the lowest id). From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py band
```

A preset the library already has is kept, whatever this folder holds.
