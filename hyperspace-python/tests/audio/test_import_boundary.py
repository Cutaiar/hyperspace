"""The audio stack imports nothing of the package but itself, tapers and motion,
and the channel its sound inputs are heard over."""

import pytest
from walls import family, imports, inside, module_of, shown

FILES = [f for stem in ("audio", "analysis", "analyzer", "bands", "bandshape", "offline", "tones") for f in family(stem)]
ALLOWED = {module_of(f)[0] for f in FILES} | {"tapers", "motion", "soundin", "sources", "channelnative"}


@pytest.mark.parametrize("path", FILES, ids=shown)
def test_the_audio_stack_imports_only_itself_tapers_and_motion(path):
    for mod, level in imports(path):
        if level:
            where = inside(path, mod, level)
            assert where and where[0] in ALLOWED, \
                f"{shown(path)} reaches up the stack: {'.' * level}{mod}"
        else:
            assert not mod.startswith("hyperspace"), f"{shown(path)} imports {mod}"
