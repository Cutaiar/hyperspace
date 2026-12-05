# The analyzer's presets

Eleven band module presets: each tunes the audio analyzer's bands, layout
included. They are not part of the app; copy them into the library's
`patches/band/`, where the band strip lists them and the APC40's clip rows
2–3 (under SHIFT) open the first eleven of that list. From `hyperspace-python/`:

```bash
uv run python tools/copy_patches.py band
```

A preset the library already has is kept, whatever this folder holds.
