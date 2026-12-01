"""The graph's areas sit in bands, left to right."""

from hyperspace import graphview

# the bands left to right, held here rather than read from `graphview.BANDS`,
# so two bands given one rank there fail this test instead of merging in it
BANDS = (
    {graphview.CONTROLLERS, graphview.AUDIO, graphview.OTHER},  # what moves the params
    {graphview.MODULATION},
    {graphview.MEDIA, graphview.SCENE_AREA},                    # what makes a picture
    {graphview.EFFECTS_AREA},                                   # what works on a picture
    {graphview.OUTPUTS_AREA},
)


def test_the_bands_are_the_layouts():
    """Each band here is one rank of `graphview.BANDS`, each rank its own,
    left to right, and every area is in one band."""
    ranks = [{graphview.BANDS[a] for a in band} for band in BANDS]
    assert all(len(r) == 1 for r in ranks), ranks
    flat = [r.pop() for r in ranks]
    assert flat == sorted(set(flat)) and len(flat) == len(set(flat)), flat
    assert set().union(*BANDS) == set(graphview.BANDS) == set(graphview.ORDER)
