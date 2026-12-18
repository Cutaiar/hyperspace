"""The retired files stay retired: no code but the migration names them.

The app keeps no list of devices on disk and no document of state beside the
patch: devices are detected against the catalog, the meta controller and this
Mac's device settings are namespaces of ``<home>/machine.json``, and a group
carries what is needed to use a device. `RETIRED` are the files and modules
that held the old model; only ``tools/migrate_library.py`` and
``tools/migration/`` read them, and only the migration's own tests (as
`test_tests_speak_current_words` names them) build them.

Every other Python file under ``hyperspace/``, ``tools/`` and ``tests/`` is
read here. A file that names a retired file fails, unless `KNOWN` holds it:
the files that still do, each for the DEBT entry named beside it, with how
many times. That count may fall, never rise, and a file whose count fell
fails until its number here is lowered, so the list only shrinks.
"""

from __future__ import annotations

import re
from pathlib import Path

from support.migration_tests import is_migration_test

ROOT = Path(__file__).resolve().parents[2]
THIS = Path(__file__).resolve()

RETIRED = re.compile(
    r"devices\.(?:here\.|last\.)?json"      # the shared device list, its copy, its on and off
    r"|\[\[devices\]\]"                     # config.toml's device tables
    r"|\bdevicelist\b|\bsharedfile\b"       # the modules that kept the list
    r"|\binstalls/|\binstall_(?:open|save|new)\b|\blibrary\.Install\b"
    r"|\b(?:bindings|players|displays|surfaces|hands)\.json"
    r"|\bconfig\.toml|\b(?:record|publish)\.here\.json")

# the migration: the only code that reads the retired files
MIGRATION = ("tools/migrate_library.py", "tools/migration/")

# path → how many times it names a retired file, and the DEBT entry it waits on
KNOWN: dict[str, tuple[int, str]] = {
    "hyperspace/config.py": (1, "config-toml-reader"),
    "hyperspace/routing.py": (5, "old-file-names-in-the-app"),
    "tools/retaper_routes.py": (4, "old-file-names-in-the-app"),
    "tests/routing/test_bindings_file.py": (4, "old-file-names-in-the-app"),
    "tests/audio/test_analyzer_devices.py": (1, "config-toml-reader"),
    "tests/devices/test_hands_daw.py": (2, "config-toml-reader"),
    "tests/devices/test_osc.py": (1, "config-toml-reader"),
    "tests/devices/test_pad_roles.py": (7, "config-toml-reader"),
    "tests/devices/test_point_clouds.py": (3, "config-toml-reader"),
    "tests/graph/test_trackpad.py": (1, "config-toml-reader"),
    "tests/host/test_placement.py": (1, "config-toml-reader"),
    "tests/library/test_config.py": (33, "config-toml-reader"),
    "tests/media/test_live_feeds.py": (3, "config-toml-reader"),
    "tests/media/test_publishing.py": (2, "config-toml-reader"),
    "tests/render/test_output_switches.py": (1, "config-toml-reader"),
    "tests/render/test_outputs.py": (1, "config-toml-reader"),
    "tests/render/test_segment_and_dream_workers.py": (3, "config-toml-reader"),
}


def _scanned() -> list[Path]:
    out = []
    for top in ("hyperspace", "tools", "tests"):
        for p in sorted((ROOT / top).rglob("*.py")):
            rel = p.relative_to(ROOT).as_posix()
            if "__pycache__" in p.parts or p.resolve() == THIS:
                continue
            if rel.startswith(MIGRATION):
                continue
            if top == "tests" and is_migration_test(p.relative_to(ROOT / "tests").as_posix()):
                continue
            out.append(p)
    return out


def _counts() -> dict[str, int]:
    out = {}
    for p in _scanned():
        n = len(RETIRED.findall(p.read_text(encoding="utf-8")))
        if n:
            out[p.relative_to(ROOT).as_posix()] = n
    return out


def test_the_modules_that_kept_the_device_list_are_gone():
    for name in ("devicelist.py", "sharedfile.py"):
        assert not (ROOT / "hyperspace" / name).exists(), name


def test_no_code_outside_the_migration_names_a_retired_file():
    got = _counts()
    new = {f: n for f, n in got.items() if f not in KNOWN}
    grew = {f: (n, KNOWN[f][0]) for f, n in got.items() if f in KNOWN and n > KNOWN[f][0]}
    assert not new, (
        "these name a retired file (devices.json, installs/, bindings.json, config.toml, …), "
        "which only tools/migrate_library.py and tools/migration/ may: build on the meta "
        "controller, the device catalog and machine.json instead (ARCHITECTURE) — "
        + ", ".join(f"{f} ({n})" for f, n in sorted(new.items())))
    assert not grew, "more names of retired files than KNOWN allows: " + ", ".join(
        f"{f} ({n} > {k})" for f, (n, k) in sorted(grew.items()))


def test_the_known_list_only_shrinks():
    got = _counts()
    stale = {f: (got.get(f, 0), n) for f, (n, _) in KNOWN.items() if got.get(f, 0) < n}
    assert not stale, "fewer names than KNOWN holds — lower these in KNOWN: " + ", ".join(
        f"{f} ({n} < {k})" for f, (n, k) in sorted(stale.items()))


def test_each_known_file_waits_on_a_debt_entry():
    debt = (ROOT / "docs" / "DEBT.md").read_text(encoding="utf-8")
    slugs = set(re.findall(r"^### (\S+)$", debt, re.MULTILINE))
    missing = {f: slug for f, (_, slug) in KNOWN.items() if slug not in slugs}
    assert not missing, f"KNOWN names DEBT entries that DEBT.md lacks: {missing}"
