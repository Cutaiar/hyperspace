"""The repository's eleven analyzer presets (``patches/band/``): their
documents by name, and a library home seeded with them as the user's band
module presets, as `tools/copy_patches.py band` puts them there."""

import json
import shutil
from pathlib import Path

from hyperspace import patches
from hyperspace.library import group_folder, slug

DIR = Path(__file__).resolve().parents[2] / "patches" / "band"
NAMES = tuple(sorted((json.loads(p.read_text())["name"] for p in DIR.glob("*.json")),
                     key=str.lower))


def doc(name: str) -> dict:
    """The preset `name`'s document, read as the library reads a band preset."""
    return patches.forward(json.loads((DIR / f"{slug(name)}.json").read_text()))


def seed(home: Path, *names: str) -> Path:
    """`names` (every preset when none) copied into `home`'s band presets folder;
    returns that folder."""
    dest = Path(home) / group_folder("band")
    dest.mkdir(parents=True, exist_ok=True)
    for name in names or NAMES:
        shutil.copyfile(DIR / f"{slug(name)}.json", dest / f"{slug(name)}.json")
    return dest
