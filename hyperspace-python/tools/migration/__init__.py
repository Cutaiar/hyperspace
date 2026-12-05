"""Old library files to the current schema, for `tools/migrate_library.py`.

The app reads only the current schema of each of its files and refuses an
older one in words that name the tool. Every step that lifts an old file
lives here, and nothing under `hyperspace/` imports it:

- `loadables`: a whole loadable patch to ``hyperspace.loadable/15``, the
  content-keyed fixes first, then `graphmigrate.forward`;
- `fragments`: a patch, a group patch or a module preset to the current
  ``hyperspace.patch``;
- `backdrops`: each backdrop node of a loadable patch or a patch as the
  composite it was;
- `shows`: a show (``hyperspace.project/2`` or ``/3``) to its install
  file, what an old show held that an old loadable patch takes, and an
  install file's tuning in today's ids;
- `retaper`: the depths onto the effects' retapered params measured along
  their tapers, for a document with no depth marker;
- `leftovers`: what an older build left in a library and a Mac's home
  that no build reads (installs in old ids, ``last_show``, the trash's old
  folder names, the retired module groups' folders).
- `bindings`: a machine's ``bindings.json`` (or its old ``midi_map.json``)
  to ``hyperspace.bindings/4``.
"""

# what a Mac or a Drive client leaves in a folder that holds no one's data: never
# read, moved or reported as a file, and no reason to keep a folder
NOTHING_FILES = ("Icon\r", "Icon", ".DS_Store")
