"""The view — the live object the view, rotation and camera params write.

`ViewState` mirrors the reference's S object (its render-relevant fields)
and is the thing `Renderer.draw` reads; `integrate` is the one direct
writer of `ang` (ARCHITECTURE §3.2, "object writer"). It lives here, apart
from render.py, so that the registry, the library and every test that
wants the plain dataclass can have it without importing moderngl.
render.py re-exports it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import fractal, writes
from .fractal import Dive
from .geometry import (
    EYE_DISTANCE,
    EYE_FOV,
    RATE,
    SHAPES,
    is_3d,
    pose_angles,
    rot_matrix,
    view_angles,
)

N_MOD = 8   # pattern.mod.* inputs the face shader reads as u_mod[N_MOD]
RED = (1.0, 43 / 255, 43 / 255)   # the points' colour, and the panel's one accent (ui.RED)

# The periods the integrated phases wrap at — a whole period
# of every use. The media path reads sin/cos of ph and 2·ph (2π); the
# field's motion reads ph, 0.7·ph and 0.9·ph (field._motion), whose common
# period is 20π (0.7·20π = 14π, 0.9·20π = 18π)
MEDIA_PERIOD = 2.0 * np.pi
INST_PERIOD = 20.0 * np.pi

# A resize node's choices — the long side it makes its
# picture at (`resize[.n].size`, an index: 4 is 256), the shape (the input's
# aspect, or square), how the crop is laid into that size (`media_tex.FITS`'
# order: a test holds them equal; written out, as this module imports no
# media module) and the filter it samples with
RESIZE_SIDES = (16, 32, 64, 128, 256, 512, 1024, 2048)
RESIZE_ASPECTS = ("input", "square")
RESIZE_FITS = ("cover", "contain", "stretch")
RESIZE_FILTERS = ("linear", "nearest")


@dataclass
class ResizeState:
    """One resize node's values (`resize[.n].*`: params.declare_resizes),
    read once a frame by the renderer (`ViewState.resize`, `graph.Frame.resizes`):
    indexes into `RESIZE_SIDES`, `RESIZE_ASPECTS`, `RESIZE_FITS` and
    `RESIZE_FILTERS`, and the crop — a normalised rect of the input, its centre
    (`crop_x`, `crop_y`, from the top left) and its size. A value, never a rebuild."""

    size: int = 4
    aspect: int = 0
    fit: int = 0
    filter: int = 0
    crop_x: float = 0.5
    crop_y: float = 0.5
    crop_w: float = 1.0
    crop_h: float = 1.0


# How often a delay takes its picture — in frames, in Hz, or in
# tempo units (the LFOs' divisions: a sixteenth … four bars), each a count of
# beats of the tempo clock (4/4: a bar is 4 beats)
DELAY_EVERY = ("frames", "Hz", "1/16", "1/8", "1/4", "1/2", "1 bar", "2 bars", "4 bars")
DELAY_BEATS = {"1/16": 0.25, "1/8": 0.5, "1/4": 1.0, "1/2": 2.0,
               "1 bar": 4.0, "2 bars": 8.0, "4 bars": 16.0}
DELAY_FRAMES_MAX = 120
DELAY_HZ = (0.1, 120.0)
# How many of the pictures it takes a delay keeps — the stack its
# readers take (`@takes stack`: Read, Trail); 1 is the z⁻¹ alone
DELAY_DEPTH = (1, 64)


@dataclass
class DelayState:
    """One delay node's values (`delay[.n].*`: params.declare_delays), read
    once a frame by the renderer (`ViewState.delay`, `graph.Frame.delays`):
    `every` an index into `DELAY_EVERY`; `frames` (1…`DELAY_FRAMES_MAX`) the
    frames between two pictures taken when it is "frames" — 1 is every frame,
    the last frame's; `hz` the pictures a second when
    it is "Hz". Between two pictures the delay holds the last one.
    `depth` is how many of the pictures it takes it keeps for a reader of
    its stack, the newest first (1: the one it shows). A value, never a
    rebuild."""

    every: int = 0
    frames: int = 1
    hz: float = 10.0
    depth: int = 1


# A matte's sources — what makes a pixel pass: its
# brightness, its own coverage (how a cut picture becomes a mask again), or
# its closeness to a keyed hue (a chroma key)
# (Key's peak measure is last, so a saved index keeps its source)
MATTE_FROM = ("luma", "alpha", "chroma", "peak")
MATTE_FEATHER = 32.0      # the most px a matte's feather blurs its mask by


@dataclass
class MatteState:
    """One matte node's values (`matte[.n].*`: params.declare_mattes),
    read once a frame by the renderer (`ViewState.mattes`, `graph.Frame.mattes`):
    `source` an index into `MATTE_FROM` (`matte.from`), `key` where a pixel starts
    to pass, `soft` the edge's width about it (0 hard), `invert`, `feather` a
    blur of the mask in px, and the keyed colour a chroma matte measures from
    (`hue` 0–1 round the wheel, `sat`). The defaults make a wired matte on a
    plain picture pass its bright half, hard-edged. A value, never a rebuild."""

    source: int = 0
    key: float = 0.5
    soft: float = 0.0
    invert: bool = False
    feather: float = 0.0
    hue: float = 1.0 / 3.0
    sat: float = 1.0
    ramp: int = 0                # an index into `KEY_RAMPS`, the key's


@dataclass
class BackdropState:
    """A backdrop past the first's alpha (`backdrop.<n>.alpha`:
    params.declare_backdrops), read once a frame by the renderer
    (`ViewState.backdrops`, `graph.Frame.backdrops`): how opaque the picture
    under its scene lies. The first backdrop's is `ViewState.backdrop_alpha`
    (`backdrop.alpha`). A value, never a rebuild."""

    alpha: float = 1.0


def eye_prefix(scene: str) -> str:
    """Scene `scene`'s eye's params' prefix: `eye` for the first, `eye.<n>`
    for `scene.<n>` (`params.instance_id`'s rule: the first keeps the
    unnumbered ids)."""
    head, _, n = scene.rpartition(".")
    return f"eye.{n}" if head == "scene" and n.isdecimal() else "eye"


@dataclass
class EyeState:
    """A scene past the first's eye (`eye.<n>.*`:
    params.declare_scenes), read once a frame by the renderer
    (`ViewState.eyes`, `graph.Frame.eyes`): a camera onto the one world —
    how wide it sees, how far from the world origin it stands and its orbit
    about it (radians, `geometry.eye_turn`), always looking at the origin. A
    new one is the default eye, pointing at the world origin. The first scene's is the view's `eye_fov`, `eye_distance`
    (`eye.fov`, `eye.distance`), with no orbit. A value, never a rebuild."""

    eye_fov: float = EYE_FOV
    eye_distance: float = EYE_DISTANCE
    eye_yaw: float = 0.0
    eye_pitch: float = 0.0


@dataclass
class CloudState:
    """One point-cloud node's values (`cloud[.n].*`:
    params.declare_clouds), read once a frame by the renderer
    (`ViewState.clouds`, `graph.Frame.clouds`). A shape with only vertices,
    so its pose and its copies carry the shape's own
    names — `zoom` (its scale: `cloud.scale`, the cloud's units in the
    world's), `yaw`, `pitch`, `pan` (world units, y down), `instances` and
    `inst_*` — and the shape's code reads them unchanged (`field.field`,
    `Renderer._copies_of`, `geometry.turn_matrix`). Its look: `size` a point's
    radius in logical px, `bright`, `colors`. The defaults draw a cloud as
    one copy at the origin, 0.3 of its units a world unit, unturned."""

    size: float = 2.0            # a point's radius, logical px
    scale: float = 0.3           # the cloud's units → world units (shape radii)
    bright: float = 1.0          # × the point's colour
    colors: bool = True          # the cloud's own colours; off (or none): white
    yaw: float = 0.0             # its turn, as camera.yaw / pitch turn the shape
    pitch: float = 0.0
    pan: list[float] = field(default_factory=lambda: [0.0, 0.0])
    instances: int = 1           # its copies, as the shape's (view.instances …)
    inst_layout: int = 0
    inst_fit: bool = False
    inst_spacing: float = 1.0
    inst_persp: float = 0.5
    inst_motion: int = 0
    inst_amp: float = 0.25
    inst_rate: float = 1.0
    inst_phase: float = 0.0      # inst_rate integrated by the host (`ViewState.integrate`)

    @property
    def zoom(self) -> float:
        """Its scale, by the shape's name for it (`field.field` reads `zoom`)."""
        return self.scale

    @property
    def screen_strokes(self) -> bool:
        """A point's size is in px whatever its copy's scale (`_copies_of`'s pad)."""
        return True


# Black is clear: what a keyed node measures a pixel's brightness
# by — the largest of r, g, b, or Rec. 709 luma — by index (`key.<node>.measure`)
KEY_MEASURES = ("peak", "luma")
# The key's ramp from clear to solid — smooth, or
# linear: at level 0, soft 1 on peak, a pixel's brightness *is* its coverage
# (the look-back's and the dream's rule)
KEY_RAMPS = ("smooth", "linear")


@dataclass
class KeyState:
    """One keyed node's black is clear (`key.<node>.*`:
    params.declare_keys), read once a frame by the renderer (`ViewState.keys`,
    `graph.Frame.keys`): `measure` an index into `KEY_MEASURES`, `level` the
    brightness at or below which a pixel is clear, `soft` the ramp above it
    (to solid at level + soft; 0 a hard edge), `keep` keep colour
    (premultiplied colour untouched, alpha from the ramp), `feather` a blur
    of the ramp in px, `invert` white is clear instead. A value, never a
    rebuild: whether a node is keyed at all is its graph's (`"keys"`)."""

    measure: int = 0
    level: float = 0.02
    soft: float = 0.1
    keep: bool = True
    feather: float = 0.0
    invert: bool = False
    ramp: int = 0                # an index into `KEY_RAMPS`


@dataclass
class CutState:
    """One cut node's values (`cut[.n].*`: params.declare_cuts),
    read once a frame by the renderer (`ViewState.cuts`, `graph.Frame.cuts`):
    `invert` keeps the hole and cuts the rest; `amount` how far the cut goes,
    0–1 — the cut-away part is the picture × (1 − amount): 1 cuts it to
    nothing, 0.5 dims it by half, 0 leaves the picture whole. The defaults
    cut fully where the mask does not pass. A value, never a rebuild."""

    invert: bool = False
    amount: float = 1.0


# the hand mask (`handmask[.n]`): the camera its hands are seen through — the
# hands layer's (the meta controller's reference eye, where a hands layer laid
# over a picture draws them) or the scene's (the loadable patch's eye, where
# hands wired into the scene draw)
HANDMASK_EYES = ("layer", "scene")
HANDMASK_GROW = 64.0      # the most px a hand mask grows (or shrinks) its polygon by
HANDMASK_FEATHER = 32.0   # the most px a hand mask's soft edge spans


@dataclass
class HandMaskState:
    """One hand mask's values (`handmask[.n].*`: params.declare_handmasks),
    read once a frame by the renderer (`ViewState.handmasks`,
    `graph.Frame.handmasks`): `eye` an index into `HANDMASK_EYES` (whose
    camera the fingertips are projected through), `grow` px the polygon is
    pushed out (negative: pulled in), `feather` the soft edge's width in px
    (0: a one-pixel anti-aliased edge), `invert`. The defaults pass the
    quadrilateral the thumbs and index fingers make, as the hands layer
    shows them. A value, never a rebuild."""

    eye: int = 0
    grow: float = 0.0
    feather: float = 0.0
    invert: bool = False


# the body mask (`bodymask[.n]`): the four joints of a fitted body
# (`skeleton.JOINTS`' names) its quadrilateral is made of, by choice
BODYMASK_QUADS = (("hands and feet", ("l_wrist", "r_wrist", "r_ankle", "l_ankle")),
                  ("shoulders and hips", ("l_shoulder", "r_shoulder", "r_hip", "l_hip")),
                  ("hands and shoulders", ("l_wrist", "l_shoulder", "r_shoulder", "r_wrist")),
                  ("head, hands and feet", ("head", "l_wrist", "l_ankle", "r_ankle", "r_wrist")))
BODYMASK_GROW = 64.0      # the most px a body mask grows (or shrinks) its polygon by
BODYMASK_FEATHER = 32.0   # the most px a body mask's soft edge spans


@dataclass
class BodyMaskState:
    """One body mask's values (`bodymask[.n].*`: params.declare_bodymasks),
    read once a frame by the renderer (`ViewState.bodymasks`,
    `graph.Frame.bodymasks`): `quad` an index into `BODYMASK_QUADS` (which
    joints the polygon is made of), `grow` px the polygon is pushed out
    (negative: pulled in), `feather` the soft edge's width in px (0: a
    one-pixel anti-aliased edge), `invert`. A value, never a rebuild."""

    quad: int = 0
    grow: float = 0.0
    feather: float = 0.0
    invert: bool = False


# A segment's modes — a person model (the worker's), a
# background model (motion: GLSL on the frame thread), and any subject
# (declared, refused in words) — and the model's levels
SEGMENT_MODES = ("person", "motion", "subject")
SEGMENT_QUALITY = ("fast", "balanced", "accurate")
SEGMENT_FEATHER = 32.0    # the most px a segment's feather blurs its matte by
SEGMENT_LEARN = (0.1, 30.0)   # motion's learn: seconds for a still thing to fade in


@dataclass
class SegmentState:
    """One segment node's values (`segment[.n].*`:
    params.declare_segments), read once a frame by the renderer
    (`ViewState.segments`, `graph.Frame.segments`): `mode` an index into
    `SEGMENT_MODES`, `quality` into `SEGMENT_QUALITY` (the model's level),
    `feather` a blur of the matte in px, `smooth` 0–1 how much of the last
    matte each new one keeps (against flicker; 0 the model's matte as it
    is), `on` (off: the input whole on `fg`, nothing on `bg` and `mask`, the
    worker idle), and motion's `sense` (how far a pixel must differ from
    the background to be foreground, 0–1) and `learn` (seconds for a still
    thing to fade into the background). The defaults add nothing to the
    model's own matte. A value, never a rebuild."""

    mode: int = 0
    quality: int = 0
    feather: float = 0.0
    smooth: float = 0.0
    on: bool = True
    sense: float = 0.1
    learn: float = 3.0


@dataclass
class ViewState(writes.Observed):
    """Mirror of the reference's S object (render-relevant fields)."""

    shape: int = 3
    speed: float = 0.30
    depth4: float = 2.6
    bright: float = 1.0
    points: bool = True
    lines: bool = True
    # the layers' opacities: 1 draws the layer as is, 0 draws the layer fully transparent; each multiplies the alpha
    # draw_scene already gives an edge or a point
    lines_alpha: float = 1.0
    points_alpha: float = 1.0
    # where the strokes' weight lives.
    # False (the default) — world space: the line width and the point
    # radius are × camera.zoom, so a stroke grows and shrinks with the shape
    # True — screen space: they keep their pixel weight
    # whatever the zoom
    screen_strokes: bool = False
    # a fractal's line order. True (the default; on a large scene it drew in
    # ~8 ms against ~21 ms sorted) — additive: its cells go to the GPU, one
    # instance each, and blend unsorted (fractal_gl.py). False — sorted: the
    # CPU makes the frame and the painter sorts it, as any shape. Not saved
    frac_additive: bool = True
    # how much detail a fractal shows (× its split
    # size's reciprocal: 2 splits a cell at half the size on screen), and how
    # far and how near its cells are drawn (octaves added to the fractal's own
    # reach, `Fractal.far` / `Fractal.near`). The look's own: saved, routable
    frac_detail: float = 1.0
    frac_far: float = 0.0
    frac_near: float = 0.0
    # a fractal's dive, in levels a second (× 1 / ratio each), signed:
    # a velocity on the zoom, integrated by `fractal.step`, so a route on it
    # dives without end and a negative one climbs back out to the whole shape.
    # The look's own: saved and routable (`view.frac_dive`)
    frac_dive: float = 0.0
    playing: bool = True
    planes: list[bool] = field(default_factory=lambda: [False, False, True, True, False, False])
    ang: list[float] = field(default_factory=lambda: [0.0] * 6)
    yaw: float = 0.0
    pitch: float = 0.0
    faces: bool = False          # translucent face fills under the wireframe
    # the faces' opacity: 0 the faint see-through fill, 1 opaque — the
    # faces then write depth before the lines and points, which they hide
    faces_opacity: float = 0.0
    three_d: bool = False        # hold a 4D shape's pose, turn it on in 3D (integrate)
    held: bool = False           # whether body is the held pose (three_d, as integrate last saw it)
    body: object = None          # a 4D shape's turn before its angles (4×4), None for none
    cut_through: bool = True     # overlay only: fills lower the window's alpha (render.py)
    # camera.zoom / camera.pan are the shape's world transform
    # (geometry.model_matrix): its scale about the world origin and its
    # position in world units (the unit circumradius; pan.y positive down)
    zoom: float = 1.0
    pan: list[float] = field(default_factory=lambda: [0.0, 0.0])
    # where the view is inside a self-similar shape (fractal.py): the host's
    # `fractal.step` re-roots zoom and pan through it each frame, so the zoom
    # never runs out. Empty for every other shape; not saved
    dive: Dive = field(default_factory=Dive)
    # the eye (eye.* — the loadable patch's): the one fixed camera
    # the scene is seen through; the defaults are project_h's divide
    # (geometry.EYE_FOV / EYE_DISTANCE), the meta controller's reference eye the hands'
    # calibration is fitted to (ghost.calibration)
    eye_fov: float = EYE_FOV           # degrees across the shorter side
    eye_distance: float = EYE_DISTANCE  # world units from the origin
    instances: int = 1           # synchronized copies, laid out by inst_layout; 0 draws nothing
    # 0 grid, 1 hex (a honeycomb spiral), 2 ring; 3–8 the 3D lattices: cubic,
    # bcc, fcc, hcp, hex prism, diamond (field.py)
    inst_layout: int = 0
    inst_fit: bool = False       # fit the field to the screen, whole copies only (field.py)
    inst_spacing: float = 1.0    # neighbour spacing, in cells
    inst_persp: float = 0.5      # a 3D lattice's own perspective: 0 flat … 1 deep
    inst_motion: int = 0         # field motion: 0 still, 1 orbit, 2 wave, 3 ripple
    inst_amp: float = 0.25       # motion amplitude, fraction of a cell (the neighbour spacing)
    inst_rate: float = 1.0       # motion angular rate, rad/s
    # the motion's phase, rad — inst_rate integrated by the
    # host (integrate), so a step on the rate changes how fast the field
    # moves and never where it is; not a param, never saved
    inst_phase: float = 0.0
    pattern: int = 0             # face pattern mode (0 = flat fill)
    pattern_mix: float = 1.0     # flat ↔ pattern blend
    # a media channel over the face pattern, with its alpha, size and path.
    # Which channel is the loadable patch graph's wire into `pattern.media`
    media_alpha: float = 1.0     # its opacity fader
    media_scale: float = 0.9     # its width, face-UV units (face spans 1.0)
    media_mode: int = 0          # its path: 0 still, 1 orbit, 2 fig-8, 3 sway
    media_amp: float = 0.15      # path amplitude about the face centre, UV units
    media_rate: float = 1.0      # path angular rate, rad/s
    # the path's phase, rad — media_rate integrated by the
    # host, as inst_phase; not a param, never saved
    media_phase: float = 0.0
    # the backdrop: a picture under the scene — which one is the
    # loadable patch graph's wire into `backdrop.image`
    backdrop_alpha: float = 1.0
    backdrop_history: bool = False   # the look-back captures the backdrop too
    # each switch node's pick (`switch[.n].select`, declared from
    # the loadable patch's graph: params.declare_switches) — switch name → 0 off,
    # 1–8 its input; read once a frame by the renderer
    switch: dict[str, int] = field(default_factory=dict)
    # each resize node's values (`resize[.n].*`, declared from the
    # loadable patch's graph: params.declare_resizes) — resize name → its state
    resize: dict[str, ResizeState] = field(default_factory=dict)
    # each delay node's rate (`delay[.n].*`, declared from the
    # loadable patch's graph: params.declare_delays) — delay name → its state
    delay: dict[str, DelayState] = field(default_factory=dict)
    # each matte node's values (`matte[.n].*`, declared from the
    # loadable patch's graph: params.declare_mattes) — matte name → its state
    mattes: dict[str, MatteState] = field(default_factory=dict)
    # each cut node's values (`cut[.n].*`, declared from the
    # loadable patch's graph: params.declare_cuts) — cut name → its state
    cuts: dict[str, CutState] = field(default_factory=dict)
    # the hand masks' values (`handmask[.n].*`, declared from the loadable
    # patch's graph: params.declare_handmasks) — hand mask name → its state
    handmasks: dict[str, HandMaskState] = field(default_factory=dict)
    # the body masks' values (`bodymask[.n].*`, declared from the loadable
    # patch's graph: params.declare_bodymasks) — body mask name → its state
    bodymasks: dict[str, BodyMaskState] = field(default_factory=dict)
    # each keyed node's black is clear (`key.<node>.*`, declared from
    # the loadable patch's graph `"keys"`: params.declare_keys) — node → its state
    keys: dict[str, KeyState] = field(default_factory=dict)
    # each segment node's values (`segment[.n].*`, declared from
    # the loadable patch's graph: params.declare_segments) — segment name → its state
    segments: dict[str, SegmentState] = field(default_factory=dict)
    # each point-cloud node's look, pose and copies (`cloud[.n].*`,
    # declared from the loadable patch's graph: params.declare_clouds) — cloud
    # name → its state
    clouds: dict[str, CloudState] = field(default_factory=dict)
    # each backdrop past the first's alpha (`backdrop.<n>.alpha`,
    # declared from the loadable patch's graph: params.declare_backdrops)
    backdrops: dict[str, BackdropState] = field(default_factory=dict)
    # each scene past the first's eye (`eye.<n>.*`, declared
    # from the loadable patch's graph: params.declare_scenes) — scene name → its
    # eye; the first scene's is this view's `eye_*`
    eyes: dict[str, EyeState] = field(default_factory=dict)
    # modulation targets (params.py rot.rate.* / pattern.mod.*): per-plane
    # rate multipliers and the face patterns' inputs — 1.0 is the undriven
    # look; an audio lane routed to them (routing.py) is what the reference
    # called PLANEDRIVE and u_bands (here the u_mod[8] uniform)
    rate: list[float] = field(default_factory=lambda: [1.0] * 6)
    pattern_mod: list[float] = field(default_factory=lambda: [1.0] * N_MOD)

    def seed_phases(self, t: float) -> None:
        """Set the field's and the media path's phases as if their rates had
        always been what they are now, `t` seconds in: what
        t × rate gives, the clock the host's integration replaces —
        `Renderer._pattern_clock`'s first call. For a pinned clock (the
        golden harness, the shot tools): seeded at t, then `integrate(dt)`
        each frame, the phase is (t + k·dt) · rate at a constant rate."""
        self.inst_phase = (t * self.inst_rate) % INST_PERIOD
        self.media_phase = (t * self.media_rate) % MEDIA_PERIOD
        for c in self.clouds.values():         # each cloud's copies, as the shape's
            c.inst_phase = (t * c.inst_rate) % INST_PERIOD

    def integrate(self, dt: float) -> None:
        """The frame() angle update: ang[p] += dt·speed·RATE[p]·rate[p].

        The 3D switch, on the frame it changes: a 4D shape is
        drawn as R(ang)·body while it is off and as T(ang)·body while it is
        on, T the 3D planes alone (geometry.view_angles). Going on, body
        takes the pose R(ang)·body had, less the 3D turn T(ang) about to be
        put back on it; going off, the reverse. The pose is the same either
        side of the switch, so nothing jumps; while it is on, w is held and
        the 3D planes turn the shape rigidly; the W planes stop.

        The field's motion and the media path are integrated
        here and not as t × rate in the draw — a step on `inst_rate` or
        `media_rate` changes the slope of the phase, never its value. Each
        is wrapped at a period of every use (`INST_PERIOD`, `MEDIA_PERIOD`)
        so it never grows. They run whether or not the turn is playing, as
        the wall clock they replace did."""
        self.inst_phase = (self.inst_phase + dt * self.inst_rate) % INST_PERIOD
        self.media_phase = (self.media_phase + dt * self.media_rate) % MEDIA_PERIOD
        for c in getattr(self, "clouds", {}).values():   # as the shape's
            c.inst_phase = (c.inst_phase + dt * c.inst_rate) % INST_PERIOD
        if self.three_d != self.held:
            R = rot_matrix(self.ang)
            T = rot_matrix([*self.ang[:3], 0.0, 0.0, 0.0])
            B = np.eye(4) if self.body is None else self.body
            self.body = (T.T @ R @ B) if self.three_d else (R.T @ T @ B)
            self.held = self.three_d
        if not self.playing:
            return
        for p in range(6 if not self.three_d else 3):
            if self.planes[p]:
                self.ang[p] += dt * self.speed * RATE[p] * self.rate[p]

    def reroot(self, reg=None, off=None, dt: float = 0.0) -> None:
        """A self-similar shape's view, re-rooted once the zoom has gone a
        level in or out (`fractal.step`): the same picture, at a zoom that
        never runs out, zoomed and turned about the middle of the screen.
        Once a frame, after `integrate`; `reg` takes the move
        onto the camera params' bases; `off`, the offset drawn after the
        shape (`shapeframe.drawn_offset`), read for the cell under the eye;
        `dt`, the frame's seconds, for the dive rate (`frac_dive`).
        Nothing for any other shape."""
        fractal.step(self, reg, off, dt)

    def pose(self) -> list[float]:
        """The spin's pose as six plane angles, each in (−π, π] — what a
        loadable patch saves (`params.POSE_IDS`) — one pose
        per picture, by one road:

        - a 3D shape: its own XY, XZ and YZ folded, the W planes 0 — body
          or none (its W planes and any body do nothing to it);
        - a 4D shape with no body turned in: its angles as drawn
          (`geometry.view_angles`: the 3D ones alone while the switch
          holds), each folded on its own plane — the same rotation *and*
          the same motion after a load (re-deriving the six
          from the matrix can pick another branch, cos < 0 on a plane,
          which turns that plane backwards once the integrator adds to it);
        - a 4D shape with a body: the turn it is drawn at — R(its
          angles)·body — read back as six angles (`geometry.pose_angles`),
          the body folded in, so a load that sets them (`set_pose`) draws
          it the same whichever way the switch stands;
        - a scene (`Shape.layers`): its layers turn at fractions of the
          angles (`spin` 0.4, −0.7 …), so a turn is not a fold of one — the
          angles as they stand, unfolded (a 3D scene's W planes 0); a 4D
          scene with a body turned in folds it as a 4D shape does, its 3D
          layers taking the folded XY, XZ and YZ (the one case not exact).

        The folded roads return angles in (−π, π]; a scene's are as they
        stand (`loadable.pose_angle` rounds both the same way)."""
        ang = [float(a) for a in self.ang]
        scene = bool(SHAPES[self.shape].layers)
        if scene and (is_3d(self.shape) or (self.body is None and not self.held)):
            return ang[:3] + [0.0] * 3 if is_3d(self.shape) else ang
        if is_3d(self.shape) or self.body is None:
            drawn = view_angles(self.shape, ang, self.held)
            return [math.remainder(float(a), 2.0 * math.pi) + 0.0 for a in drawn]
        B = np.asarray(self.body, dtype=np.float64)
        return pose_angles(rot_matrix(view_angles(self.shape, ang, self.held)) @ B)

    def set_pose(self, angles) -> None:
        """Set the turn to six plane angles (`pose`): no body, the 3D switch
        not yet holding — the next `integrate` folds the pose into a fresh
        body if the switch is on, the same pose either side, and a draw
        before it sees R(angles) alone, the same picture."""
        self.ang = [float(a) for a in angles]
        self.body = None
        self.held = False
