"""The picture spike: what it costs the render side to hand its pictures to a
control window in another process on the same Mac, by Syphon (``s1``), by
raw IOSurface (``s2``) or by shared memory with a readback (``s3``), against
sending nothing (``none``), with one and with two panels reading.

    uv run python -m tools.picture_spike.run            # the whole matrix, from hyperspace-python/

`run.py` is the driver, `producer.py` the render side, `reader.py` a panel,
`transports.py` the three options and `common.py` what they share;
`pacing.py` runs a panel's pacings against a display (`python -m
tools.picture_spike.pacing`)."""
