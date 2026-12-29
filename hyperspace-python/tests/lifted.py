"""Old documents lifted to the current schema by the tool's code
(`tools/migration/`), for the tests that build an old file in code and
check what the app makes of it once migrated. The app itself reads only
the current schema."""

from __future__ import annotations

from tools.migration import fragments, loadables


def lifted(doc: dict, **kw) -> dict:
    """Loadable patch document `doc`, of any schema the ladder knows, as its
    ``/15`` (`loadables.migrate`; `kw` its show, clouds and specs)."""
    return loadables.migrate(doc, **kw).doc


def lifted_patch(doc: dict) -> dict:
    """A fragment or group patch, of any schema the ladder knows, as the
    current ``hyperspace.patch`` (`fragments.forward`)."""
    return fragments.forward(doc)
