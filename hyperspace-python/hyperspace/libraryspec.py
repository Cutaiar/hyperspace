"""The library's words: the document kinds a command names by group (the
loadable patches, the patches, the playlists), the groups that
keep no module presets, what a launch may open, and the error a library call raises.

A leaf of the standard library: what the library (`library`) files by and
what the panel names a kind by."""

from __future__ import annotations

LOADABLE = "loadable"       # the loadable patches' group and folder, a document kind (loadable.py)
PATCHES = "patches"         # <root>/patches/: the spawnable patches and the module presets
PLAYLISTS = "playlists"     # <root>/playlists/: the playlists (playlist.py)
INSTALLS = "installs"       # the library's folder of an older build's install files, the migration's
# groups with no module presets: `fx`, the effects are the graph's; `hands`, the
# feel keeps its defaults, and a patch that wants other ones says so itself
NO_PRESETS = ("fx", "hands")


class LibraryError(Exception):
    pass
# what a launch opens on a Mac (`Library.launch`): the meta controller's startup
# patch; the patch loaded or saved last there; or the startup patch under the
# panel's start screen of the recent patches
LAUNCH_STARTUP, LAUNCH_LATEST, LAUNCH_SCREEN = "startup", "latest", "screen"
LAUNCH_OPENS = (LAUNCH_STARTUP, LAUNCH_LATEST, LAUNCH_SCREEN)
