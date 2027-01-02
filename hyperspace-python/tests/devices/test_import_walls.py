"""devices.py is the one importer of adapters, and the hands package stays liftable."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest
from walls import family, imports, inside, module_of, shown

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "hyperspace"

# the adapters to *this* host: extracting means replacing them. Everything else
# in the package is the instrument, a new file included: no host imports allowed.
ADAPTERS = ("device", "panel")
FILES = family("hands")
INSTRUMENT = [f for f in FILES if not any(a in module_of(f)[1:2] for a in ADAPTERS)]

OFF_SCRIPT = """
import sys
from hyperspace import devices
rig = devices.DeviceRegistry([{"role": "phone", "kind": "osc", "enabled": False}])
rig.open_all()
print(rig.get("phone").status, "pythonosc" in sys.modules)
"""


@pytest.mark.slow
def test_an_off_osc_entry_imports_no_osc_library():
    """`pythonosc` is imported only when an entry opens a server."""
    out = subprocess.run([sys.executable, "-c", OFF_SCRIPT], capture_output=True, text=True,
                         check=False, cwd=str(ROOT), timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "off False"


def _names_osc(tree) -> list[str]:
    """Where a module's *code* (not its comments or docstrings) names the
    OSC device: an import of `osc`, the class, or the kind string — as the
    enclosing top-level function's name ("" at module level)."""
    out: list[str] = []
    for top in tree.body:
        where = top.name if isinstance(top, ast.FunctionDef | ast.ClassDef) else ""
        docs = {id(n.value) for n in ast.walk(top)
                if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
        for n in ast.walk(top):
            hit = (isinstance(n, ast.ImportFrom)
                   and (n.module in ("osc", "hyperspace.osc")
                        or (n.module in (None, "hyperspace") and any(a.name == "osc"
                                                                     for a in n.names)))
                   or isinstance(n, ast.Import) and any(a.name == "hyperspace.osc"
                                                        for a in n.names)
                   or isinstance(n, ast.Name) and n.id == "OscDevice"
                   or isinstance(n, ast.Constant) and n.value == "osc" and id(n) not in docs)
            if hit:
                out.append(where)
    return out


@pytest.mark.slow
def test_only_osc_py_and_the_kind_table_name_the_osc_device():
    """The OSC device is named by `osc.py`, the program that reads it
    and the engine's end of that, and the registry's kind table (`devices.kinds`) — and by the hot
    reloader's watch list, which lists every module — and, as the meta
    controller's own output, by the state that holds its entries (`metastore`'s
    keys, `MetaState`) and the store that lists them for the registry
    (`detected.META_KINDS`), each at module level or in that one class; nowhere
    else, and `app.py` not at all."""
    naming = {str(p.relative_to(PKG)): _names_osc(ast.parse(p.read_text()))
              for p in PKG.rglob("*.py")}
    naming = {k: v for k, v in naming.items() if v}
    assert naming.keys() - {"oscsource.py", "oscin.py"} == {
        "computers.py", "detected.py", "devices.py", "hotreload.py", "library.py", "metastore.py", "osc.py"}
    assert set(naming["computers.py"]) == {"Computers"}          # no unit of another computer's
    assert set(naming["devices.py"]) == {"kinds"}
    assert set(naming["hotreload.py"]) == {""}                   # MODULES
    assert set(naming["detected.py"]) == {""}                    # META_KINDS
    assert set(naming["metastore.py"]) == {""}                   # KEYS
    assert set(naming["library.py"]) == {"MetaState"}            # its entries, saved
    assert re.search(r"\bosc\b", (PKG / "app.py").read_text(), re.IGNORECASE) is None


def test_the_hands_instrument_imports_nothing_from_the_host_and_runs_without_it():
    for path in INSTRUMENT:
        for mod, level in imports(path):
            if level:                   # relative: only inside this package, never an adapter
                where = inside(path, mod, level) or ()
                assert where == ("writes",) or (
                    where[:1] == ("hands",) and where[1:2] and where[1] not in ADAPTERS), \
                    f"{shown(path)} reaches outside the instrument: {'.' * level}{mod}"
            else:
                assert not mod.startswith("hyperspace"), f"{shown(path)} imports {mod}"

    # only the device and panel adapters know the host
    reaching = [shown(f) for f in FILES
                if any((inside(f, m, lv) or ("",))[0] not in ("hands", "writes") if lv
                       else m.startswith("hyperspace") for m, lv in imports(f))]
    assert reaching == ["hands/device.py", "hands/panel.py"]

    # no registry, no router, no MIDI, no SDK: it still produces values
    from hyperspace.hands import HandSettings, HandsIO

    class Source:                        # the whole host contract for input
        status, on = "fake", True

        def latest(self):
            palm = type("P", (), {"x": 0.0, "y": 200.0, "z": 0.0})()
            ns = type("N", (), {})
            h = ns()
            h.type, h.confidence = ns(), 1.0
            h.type.name = "Right"
            h.grab_strength = h.pinch_strength = h.grab_angle = 0.0
            h.pinch_distance = 80.0
            h.palm = ns()
            h.palm.position = h.palm.normal = h.palm.direction = palm
            h.palm.width = 90.0
            from hyperspace.hands.leapwire import features
            return 1, 0.0, {"right": (features(h), 1.0)}

    io = HandsIO(HandSettings.from_config({}), {}, source=Source(), out=None)
    io.poll(1 / 60)                      # no midi, no router
    assert len(io.lanes()) == 46
    io.close()
