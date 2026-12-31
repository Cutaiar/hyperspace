"""The modulators' and the clock's words: each one's param group, the LFO's
syncs and rest, an envelope's modes, stages and stage-time range, the
sequencer's lane envelopes, and the clock's meters and lanes.

A leaf of the standard library: what the modulators (`lfo`, `envelope`,
`sequencer`) and the clock (`tempo`) run by and what the panel draws by."""

from __future__ import annotations

# the LFOs: `lfo.<n>.*`
LFO_GROUP = "lfo"
# the tempo clock's lanes (`tempo.Clock.publish`), every deck's: dotted, so it is no
# plain word an OSC device may have for its role, which is a scheme too
CLOCK_SCHEME = "tempo.clock"
LFO_SYNCS = ["Hz", "4 bars", "2 bars", "1 bar", "1/2", "1/4", "1/8", "1/16"]
LFO_REST = 0.5

# what drives a node's clock, `<node>.clock` (a timed effect's, a shape's spin,
# a faces pattern's): its own speed, a division of the tempo (`<node>.division`)
# or an LFO's cycle (`<node>.lfo`)
CLOCK_MODES = ["free", "tempo", "lfo"]
CLOCK_FREE, CLOCK_TEMPO, CLOCK_LFO = range(len(CLOCK_MODES))
CLOCK_DIVISIONS = [s for s in LFO_SYNCS if s != "Hz"]    # an LFO's, without free-running
DIVISION_DEFAULT = CLOCK_DIVISIONS.index("1 bar")

# the envelopes: the registry group and the id prefix ``env.<n>``
ENV_GROUP = "env"
ENV_MODES = ["gate", "one-shot"]
GATE, ONE_SHOT = 0, 1
STAGES = ("idle", "attack", "hold", "decay", "sustain", "release")
IDLE, ATTACK, HOLD, DECAY, SUSTAIN, RELEASE = range(6)
T_LO, T_HI = 0.001, 8.0      # every stage time's log range, s (or beats)
LANE_ENVS = (1, 2, 3, 4, 5)   # the sequencer's lane envelopes: always there

# the sequencer: `seq.*`
SEQ_GROUP = "seq"

# the clock: `tempo.*`
TEMPO_GROUP = "tempo"
# append-only: a saved meter is its index here
METERS = ("2/4", "3/4", "4/4", "5/4", "6/8", "7/8", "9/8", "12/8")
