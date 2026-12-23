"""An app of its own with one window holding a file to drag, for a drop that
comes from another app: ``python drag_source.py FILE X Y``. It prints
``ready`` once its window is up and runs until it is killed."""

from __future__ import annotations

import sys

import objc
from AppKit import (
    NSApplication,
    NSApplicationActivationPolicyRegular,
    NSBackingStoreBuffered,
    NSColor,
    NSDraggingItem,
    NSDragOperationCopy,
    NSRectFill,
    NSScreen,
    NSView,
    NSWindow,
    NSWindowStyleMaskTitled,
)
from Foundation import NSURL, NSObject

SIZE = 160.0


class Tile(NSView):
    path = ""

    def drawRect_(self, rect):
        NSColor.systemOrangeColor().setFill()
        NSRectFill(self.bounds())

    def acceptsFirstMouse_(self, event):
        return True

    def mouseDown_(self, event):
        url = NSURL.fileURLWithPath_(self.path)
        item = NSDraggingItem.alloc().initWithPasteboardWriter_(url)
        item.setDraggingFrame_contents_(self.bounds(), None)
        self.beginDraggingSessionWithItems_event_source_([item], event, self)

    @objc.typedSelector(b"Q@:@q")
    def draggingSession_sourceOperationMaskForDraggingContext_(self, session, context):
        return NSDragOperationCopy


class Delegate(NSObject):
    pass


def main(path: str, x: float, y: float) -> None:
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyRegular)
    height = NSScreen.screens()[0].frame().size.height
    win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
        ((x, height - y - SIZE), (SIZE, SIZE)), NSWindowStyleMaskTitled, NSBackingStoreBuffered, False)
    tile = Tile.alloc().initWithFrame_(((0, 0), (SIZE, SIZE)))
    tile.path = path
    win.setContentView_(tile)
    win.makeKeyAndOrderFront_(None)
    app.activateIgnoringOtherApps_(True)
    print("ready", flush=True)
    app.run()


if __name__ == "__main__":
    main(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]))
