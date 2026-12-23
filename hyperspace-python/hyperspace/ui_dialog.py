"""The panel's native file dialogs: the Mac's own (AppKit's `NSSavePanel` for
save so it opens expanded, sized, in list view, and with no prefilled name;
`portable_file_dialogs` for open and as the non-Mac fallback), opened by the
process that draws the panel, on its main thread, wherever the engine runs. A
dialog answers on a later frame (`ready`, `result`), and what the panel sends
the engine is the path picked, in a command or a read
(`ui.Panel.open_file_dialog`, `ui_media`'s Add file…, `ui_browse`'s open and
save to); the panel opens no file itself.

`use(stand_in)` puts a stand-in in place of the native dialog (a module or
object with ``open_file(title, folder, filters)`` and ``save_file(title, path,
filters)``), for a test or a tool with no native dialog; `use(None)` puts the
Mac's own back."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

SAVE_SIZE = (1020, 648)                 # expanded macOS save panel size in logical points
_LIST_VIEW = 2                          # NSNavPanelFileListMode: list view
_VIEW_BRIDGE_DOMAIN = "com.apple.ViewBridge.masquerading-service-lacks-host-bundle-identifier"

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


def _split_save_path(path: str) -> tuple[str, str]:
    """Split `path` into ``(folder, filename)``. A directory (or a path ending
    with a separator) yields an empty filename so the save field opens blank."""
    if not path:
        return ("", "")
    seps = ("/", os.sep)
    if path.endswith(seps) or os.path.isdir(path):
        return (path.rstrip("/" + os.sep) or path, "")
    p = Path(path)
    return (str(p.parent), p.name)


def _filter_extensions(filters: list[str]) -> list[str]:
    """File extensions from alternating ``[label, pattern, ...]`` filter pairs."""
    exts: list[str] = []
    for pattern in filters[1::2]:
        for token in pattern.split():
            if token.startswith("*."):
                ext = token[2:]
                if ext and "*" not in ext and "?" not in ext and ext not in exts:
                    exts.append(ext)
    return exts


def _clamped_save_size(appkit: Any) -> tuple[int, int]:
    w, h = SAVE_SIZE
    screen = appkit.NSScreen.mainScreen()
    if screen is not None:
        vf = screen.visibleFrame().size
        w = min(w, max(400, int(vf.width) - 40))
        h = min(h, max(300, int(vf.height) - 40))
    return (w, h)


def _configure_mac_save_defaults(foundation: Any, size: tuple[int, int]) -> None:
    """Write expanded, sized, list-view defaults for `NSSavePanel` to the
    domains macOS's OpenAndSavePanelService reads."""
    domains = [foundation.NSUserDefaults.standardUserDefaults()]
    if foundation.NSBundle.mainBundle().bundleIdentifier() is None:
        # Unbundled Python processes read panel prefs from ViewBridge's fallback domain.
        suite = foundation.NSUserDefaults.alloc().initWithSuiteName_(_VIEW_BRIDGE_DOMAIN)
        if suite is not None:
            domains.append(suite)
    size_str = f"{{{size[0]}, {size[1]}}}"
    for d in domains:
        d.setBool_forKey_(True, "NSNavPanelExpandedStateForSaveMode")
        d.setBool_forKey_(True, "NSNavPanelExpandedStateForSaveMode2")
        d.setObject_forKey_(size_str, "NSNavPanelExpandedSizeForSaveMode")
        d.setInteger_forKey_(_LIST_VIEW, "NSNavPanelFileListModeForSaveMode2")
        d.setInteger_forKey_(_LIST_VIEW, "NSNavPanelFileLastListModeForSaveModeKey")
        d.synchronize()


class _MacSaveDialog:
    """Non-blocking macOS `NSSavePanel` matching `portable_file_dialogs`'s
    ``ready()`` / ``result()`` interface."""

    def __init__(self, appkit: Any, foundation: Any,
                 title: str, path: str, filters: list[str]) -> None:
        self._done = False
        self._result = ""
        _configure_mac_save_defaults(foundation, _clamped_save_size(appkit))
        folder, name = _split_save_path(path)
        panel = appkit.NSSavePanel.savePanel()
        panel.setMessage_(title)
        if folder:
            panel.setDirectoryURL_(foundation.NSURL.fileURLWithPath_(folder))
        panel.setNameFieldStringValue_(name)
        panel.setCanCreateDirectories_(True)
        exts = _filter_extensions(filters)
        if exts:
            panel.setAllowedFileTypes_(exts)
        self._panel: Any = panel
        ok = appkit.NSModalResponseOK

        def complete(resp: int) -> None:
            url = panel.URL() if resp == ok else None
            self._result = str(url.path()) if url is not None else ""
            self._done = True
            self._panel = None
            self._handler = None

        self._handler: Any = complete
        panel.beginWithCompletionHandler_(complete)

    def ready(self) -> bool:
        return self._done

    def result(self) -> str:
        return self._result


def _mac_save_file(title: str, path: str, filters: list[str]) -> _MacSaveDialog:
    import AppKit
    import Foundation

    return _MacSaveDialog(AppKit, Foundation, title, path, filters)


def open_file(title: str, folder: str, filters: list[str]) -> Any:
    """An open dialog on `folder` ("": the system's choice): `ready()`, then
    `result()`, the paths picked (none: cancelled). Raises where there is no
    dialog."""
    return _dialogs().open_file(title, folder, filters)


def save_file(title: str, path: str, filters: list[str]) -> Any:
    """A save dialog on `path` (a folder opens with no prefilled name; a file
    path prefills its name): `ready()`, then `result()`, the path picked ("":
    cancelled). Raises where there is no dialog."""
    if _stand_in is not None:
        return _stand_in.save_file(title, path, filters)
    if sys.platform == "darwin":
        try:
            return _mac_save_file(title, path, filters)
        except ImportError:
            pass
    if path and os.path.isdir(path) and not path.endswith(("/", os.sep)):
        path = os.path.join(path, "")
    return _dialogs().save_file(title, path, filters)
