"""The panel's native file dialogs: the Mac's own (portable_file_dialogs),
opened by the process that draws the panel, on its main thread, wherever
the engine runs. A dialog answers on a later frame (`ready`, `result`), and
what the panel sends the engine is the path picked, in a command or a read
(`ui.Panel.open_file_dialog`, `ui_media`'s Add file…, `ui_browse`'s open and
save to); the panel opens no file itself.

`use(stand_in)` puts a stand-in in place of portable_file_dialogs (a module
or object with ``open_file(title, folder, filters)`` and ``save_file(title,
path, filters)``), for a test or a tool with no native dialog; `use(None)`
puts the Mac's own back."""

from __future__ import annotations

from typing import Any

_stand_in: Any = None


def use(stand_in: Any) -> None:
    """Dialogs from `stand_in` from now on; None: the native ones."""
    global _stand_in
    _stand_in = stand_in


def _dialogs() -> Any:
    if _stand_in is not None:
        return _stand_in
    from imgui_bundle import portable_file_dialogs as pfd

    return pfd


def open_file(title: str, folder: str, filters: list[str]) -> Any:
    """An open dialog on `folder` ("": the system's choice): `ready()`, then
    `result()`, the paths picked (none: cancelled). Raises where there is no
    dialog."""
    return _dialogs().open_file(title, folder, filters)


def save_file(title: str, path: str, filters: list[str]) -> Any:
    """A save dialog with `path` typed in: `ready()`, then `result()`, the
    path picked ("": cancelled). Raises where there is no dialog."""
    return _dialogs().save_file(title, path, filters)
