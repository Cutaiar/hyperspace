"""Old library files to the current schema, for `tools/migrate_library.py`.

The app reads only the current schema of each of its files and refuses an
older one in words that name the tool. Every step that lifts an old file
lives here, and nothing under `hyperspace/` imports it:

- `loadables`: a whole loadable patch to ``hyperspace.loadable/14``, the
  content-keyed fixes first, then `graphmigrate.forward`;
- `fragments`: a patch, a group patch or a module preset to the current
  ``hyperspace.patch``;
- `backdrops`: each backdrop node of a loadable patch or a patch as the
  composite it was;
- `shows`: a show (``hyperspace.project/2`` or ``/3``) to its install
  file, and what an old show held that an old loadable patch takes.
- `bindings`: a machine's ``bindings.json`` (or its old ``midi_map.json``)
  to ``hyperspace.bindings/4``.
"""
