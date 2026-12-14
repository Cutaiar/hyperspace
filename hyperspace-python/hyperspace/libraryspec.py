"""The library's words: the document kinds a command names by group (the
loadable patches, the patches, the playlists, the installs), the groups that
keep no module presets, and the error a library call raises.

A leaf of the standard library: what the library (`library`) files by and
what the panel names a kind by."""

from __future__ import annotations

LOADABLE = "loadable"       # the loadable patches' group and folder, a document kind (loadable.py)
PATCHES = "patches"         # <root>/patches/: the spawnable patches and the module presets
PLAYLISTS = "playlists"     # <root>/playlists/: the playlists (playlist.py)
INSTALLS = "installs"       # <library>/installs/: one install file per install
# groups with no module presets: `fx`, the effects are the graph's; `hands`, the
# feel keeps its defaults, and a patch that wants other ones says so itself
NO_PRESETS = ("fx", "hands")


class LibraryError(Exception):
    pass
