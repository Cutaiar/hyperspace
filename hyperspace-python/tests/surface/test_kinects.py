"""A Kinect's verbs, reads and crop: `kinect` and `kinect_ask` read it and keep its
trackers running, ``fit`` and ``people`` set them; ``request`` and ``place`` reach the device the
role names through the device registry, checked in the device's words and asked
nothing when refused or dry, and are no undo step; ``crop`` lands a cloud
node's crop quads through the edit layer as one undo step, asked dry first;
`cloud_crop` reads them back. All are the panel's alone."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import bodytrack, cropquads, devices, graphview, kinect, peopletrack, surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.wire import server as wire_server

ROLE = "room"
SQUARE = {"centre": [0.0, 0.0, 2.0], "size": [1.0, 1.0]}


class Kinect:
    """What the verbs reach of a `KinectDevice`."""

    role, kind = ROLE, "kinect"

    def __init__(self, live: bool = True):
        self.telemetry = SimpleNamespace(live=live)
        self.options = kinect.Options()
        self.asked: list[tuple] = []
        self.placed: list[dict] = []

    def request(self, kind, value=None):
        self.asked.append((kind, value))
        return ""

    def place(self, **changes):
        self.placed.append(changes)
        o, why = kinect.placed(self.options, changes)
        if o is not None:
            self.options = o
        return why


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.dev = Kinect()
    r.api.devices = devices.DeviceRegistry(devices=[r.dev])
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        try:
            r.cd.poll(DT, r.t)
        except RuntimeError:
            pass
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *cmds, **kw):
    got = []
    r.cd.send(c, Batch(c.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _request(kind, value=None, role=ROLE):
    return Command("request", role, {"kind": kind} if value is None else {"kind": kind, "value": value})


# ---- request and place

def test_a_request_reaches_the_kinect_by_its_role_and_is_no_undo_step(rig):
    was = labels(rig)
    for cmd in (_request("tilt", 12.0), _request("led", 4), _request("restart")):
        got = _send(rig, rig.panel, cmd, label="kinect")
        assert got.ok, got.refusal
        assert got.results[0] == {"verb": "request", "id": ROLE, "kind": cmd.args["kind"], "said": ""}
    assert rig.dev.asked == [("tilt", 12.0), ("led", 4), ("restart", None)]
    _frame(rig, SETTLE)
    assert labels(rig) == was


@pytest.mark.parametrize("cmd,code,words", [
    (_request("tilt", "up"), "bad-value", "tilt 'up' is not a number"),
    (_request("led", 5), "bad-value", "led 5 is not one of"),
    (_request("spin", 1), "bad-value", "'spin' is not a Kinect request"),
    (_request("tilt", 3.0, role="nope"), "no-node", "no Kinect nope is among the devices"),
], ids=["not-a-number", "no-such-led", "no-such-request", "no-such-kinect"])
def test_a_request_the_kinect_would_refuse_is_refused_in_its_words_and_asks_nothing(rig, cmd, code,
                                                                                   words):
    got = _send(rig, rig.panel, cmd)
    assert not got.ok and got.refusal.code == code and got.refusal.words.startswith(words)
    assert rig.dev.asked == []


def test_a_request_of_a_kinect_with_no_sensor_is_refused_and_a_dry_one_asks_nothing(rig):
    rig.dev.telemetry.live = False
    got = _send(rig, rig.panel, _request("tilt", 3.0))
    assert not got.ok and got.refusal.code == "refused" and got.refusal.words == "no Kinect is connected"
    rig.dev.telemetry.live = True
    dry = _send(rig, rig.panel, _request("tilt", 3.0), dry=True)
    assert dry.ok and dry.dry and rig.dev.asked == []


def test_a_placement_lands_for_this_run_and_one_the_entry_would_refuse_is_refused(rig):
    assert _send(rig, rig.panel, Command("place", ROLE, {"far": 3.0, "mirror": False})).ok
    assert rig.dev.placed == [{"far": 3.0, "mirror": False}]
    assert rig.dev.options.far == 3.0 and rig.dev.options.mirror is False
    bad = _send(rig, rig.panel, Command("place", ROLE, {"near": 3.5}))
    assert not bad.ok and bad.refusal.code == "bad-value"
    assert bad.refusal.words == "near = 3.5 and far = 3: 0 <= near < far"
    none = _send(rig, rig.panel, Command("place", ROLE))
    assert not none.ok and none.refusal.code == "bad-command"
    assert _send(rig, rig.panel, Command("place", ROLE, {"step": 4}), dry=True).ok
    assert rig.dev.placed == [{"far": 3.0, "mirror": False}]


def test_a_kinects_verbs_are_the_panels_alone_and_each_a_batch_of_its_own(rig):
    for role in (surface.PERFORMER, surface.PLUGIN):
        c = rig.api.hello(role, role=role)
        for cmd in (_request("tilt", 3.0), Command("place", ROLE, {"far": 3.0})):
            got = _send(rig, c, cmd)
            assert not got.ok and got.refusal.code == "role", (role, cmd)
    two = _send(rig, rig.panel, _request("tilt", 3.0), _request("led", 1))
    assert not two.ok and two.refusal.code == "bad-command"
    assert rig.dev.asked == [] and rig.dev.placed == []


def test_a_request_names_its_kind_in_words(rig):
    assert isinstance(Command.from_json({"verb": "request", "id": ROLE}), surface.Refusal)
    assert isinstance(Command.from_json({"verb": "request", "id": ROLE, "kind": 3}), surface.Refusal)
    got = Command.from_json({"verb": "request", "id": ROLE, "kind": "tilt", "value": 2})
    assert got == _request("tilt", 2)


# ---- the crop

def _cloud(r) -> str:
    """A cloud node naming the Kinect, added to the loaded patch: its name."""
    e = graphview.Edit(graph=r.loaded_patch.graph)
    assert graphview.render_add(e, "cloud") is None
    assert graphview.set_cloud_device(graphview.Edit(graph=r.loaded_patch.graph), e.added, ROLE) is None
    return e.added


def _crop(r, cloud: str) -> tuple:
    return next(c.crop for c in r.loaded_patch.graph.spec.clouds if c.name == cloud)


def test_a_crop_lands_the_cloud_nodes_quads_as_one_step_that_undoes_and_reads_back(rig):
    cloud = _cloud(rig)
    assert rig.api.cloud_crop(rig.panel, ROLE) == {"cloud": cloud, "quads": []}
    assert rig.api.cloud_crop(rig.panel, "nope") is None
    before = rig.loaded_patch.graph.doc
    got = _send(rig, rig.panel, Command("crop", cloud, {"quads": [SQUARE]}), label="crop it")
    assert got.ok, got.refusal
    assert _crop(rig, cloud) == cropquads.read([SQUARE])
    assert rig.api.cloud_crop(rig.panel, ROLE) == {"cloud": cloud, "quads": [SQUARE]}
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: crop it"
    rig.undo.undo()
    assert rig.loaded_patch.graph.doc == before and _crop(rig, cloud) == ()


def test_a_crop_is_asked_dry_first_and_refused_in_the_edit_layers_words(rig):
    cloud = _cloud(rig)
    before = rig.loaded_patch.graph.doc
    assert _send(rig, rig.panel, Command("crop", cloud, {"quads": [SQUARE]}), dry=True).ok
    gone = _send(rig, rig.panel, Command("crop", "cloud.9", {"quads": [SQUARE]}))
    assert not gone.ok and gone.refusal.code == "no-node"
    assert gone.refusal.words == graphview.CLOUD_NO_SUCH.format(cloud="cloud.9")
    bad = _send(rig, rig.panel, Command("crop", cloud, {"quads": [{"centre": [0, 0, 2]}]}))
    assert not bad.ok and bad.refusal.code == "bad-value"
    assert bad.refusal.words.startswith("crop quad 1: size is not")
    performer = _send(rig, rig.api.hello("telephone"), Command("crop", cloud, {"quads": []}))
    assert not performer.ok and performer.refusal.code == "role"
    assert isinstance(Command.from_json({"verb": "crop", "id": cloud, "quads": "none"}),
                      surface.Refusal)
    assert rig.loaded_patch.graph.doc == before


# ---- the read, the fit and the people

def _trackers(dev):
    """`dev` with a body and a people tracker that have run nothing (no thread)."""
    dev.tracker = bodytrack.BodyTracker(ROLE, start=False)
    dev.people_tracker = peopletrack.PeopleTracker(ROLE, backend=lambda: "unused", start=False)
    return dev


def _sensor(rig):
    rig.dev.telemetry = kinect.Telemetry(live=True)
    rig.dev.status, rig.dev.watched = "connected", 0
    rig.dev.watch = lambda: setattr(rig.dev, "watched", rig.dev.watched + 1)
    return _trackers(rig.dev)


def test_the_read_is_the_panels_alone_has_the_device_measure_and_crosses_the_wire(rig):
    dev = _sensor(rig)
    got = rig.api.kinect(rig.panel, ROLE)
    assert dev.watched == 1 and got["status"] == "connected" and got["telemetry"]["live"]
    assert got["options"]["far"] == dev.options.far and got["driven"] == []
    assert got["fit"]["body"] is None and got["fit"]["wanted"] is False
    assert got["people"]["people"] == [] and got["people"]["most"] == dev.people_tracker.settings.max_people
    assert wire_server.unfit(got) is None
    assert rig.api.kinect(rig.panel, "nope") is None
    del dev.people_tracker
    assert rig.api.kinect(rig.panel, ROLE)["people"] is None
    other = rig.api.hello("telephone")
    assert isinstance(rig.api.kinect(other, ROLE), surface.Refusal)
    assert isinstance(rig.api.kinect_ask(other, ROLE, "body"), surface.Refusal)


def test_asking_for_the_body_or_the_people_runs_that_tracker_only(rig):
    dev = _sensor(rig)
    assert rig.api.kinect_ask(rig.panel, ROLE, "body") is True
    assert dev.tracker.wanted and not dev.people_tracker.wanted
    assert rig.api.kinect_ask(rig.panel, ROLE, "people") is True and dev.people_tracker.wanted
    assert rig.api.kinect_ask(rig.panel, ROLE, "faces") is False
    assert rig.api.kinect_ask(rig.panel, "nope", "body") is False


def test_fit_and_people_set_the_trackers_and_are_no_undo_step(rig):
    dev = _sensor(rig)
    was = labels(rig)
    for cmd in (Command("fit", ROLE, {"weights": {"rest": 0.0}, "iterations": 9, "height": 1.8,
                                      "reseed": True}),
                Command("people", ROLE, {"most": 3, "cut": False, "cut_far": 2.5, "forget": True})):
        got = _send(rig, rig.panel, cmd)
        assert got.ok, got.refusal
    fit, s = dev.tracker.fit, dev.people_tracker.settings
    assert (fit.weights["rest"], fit.iterations, fit.height, dev.tracker._forget) == (0.0, 9, 1.8, True)
    assert (s.max_people, s.cut, s.cut_far, dev.people_tracker._forget) == (3, False, 2.5, True)
    assert _send(rig, rig.panel, Command("fit", ROLE, {"height": None})).ok
    assert _send(rig, rig.panel, Command("people", ROLE, {"cut_far": None})).ok
    assert fit.height is None and s.cut_far is None
    _frame(rig, SETTLE)
    assert labels(rig) == was


@pytest.mark.parametrize("verb,args,code", [
    ("fit", {"weights": {"nope": 1.0}}, "bad-value"),
    ("fit", {"weights": {"rest": -1.0}}, "bad-value"),
    ("fit", {"iterations": 0}, "bad-value"),
    ("fit", {"height": 0.2}, "bad-value"),
    ("fit", {"reseed": False}, "bad-value"),
    ("fit", {}, "bad-command"),
    ("people", {"most": 0}, "bad-value"),
    ("people", {"cut": 1}, "bad-value"),
    ("people", {"cut_far": 99.0}, "bad-value"),
    ("people", {"forget": "yes"}, "bad-value"),
    ("people", {}, "bad-command"),
])
def test_a_tracker_setting_that_is_refused_changes_nothing(rig, verb, args, code):
    dev = _sensor(rig)
    was = (dict(dev.tracker.fit.weights), dev.tracker.fit.iterations, dev.people_tracker.settings.max_people)
    got = _send(rig, rig.panel, Command(verb, ROLE, args))
    assert not got.ok and got.refusal.code == code, got.refusal
    assert was == (dev.tracker.fit.weights, dev.tracker.fit.iterations,
                   dev.people_tracker.settings.max_people)


def test_a_kinect_without_a_tracker_refuses_its_verb_and_a_performer_has_neither(rig):
    for verb, args, words in (("fit", {"iterations": 3}, "fits no body"),
                              ("people", {"most": 2}, "finds no people")):
        got = _send(rig, rig.panel, Command(verb, ROLE, args))
        assert not got.ok and got.refusal.code == "refused" and words in got.refusal.words
    _sensor(rig)
    performer = rig.api.hello("telephone")
    for cmd in (Command("fit", ROLE, {"iterations": 3}), Command("people", ROLE, {"most": 2})):
        got = _send(rig, performer, cmd)
        assert not got.ok and got.refusal.code == "role"
