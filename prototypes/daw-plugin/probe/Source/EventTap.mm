// The app-wide side of the probe: an NSEvent local monitor sees every key,
// modifier and wheel event the host application takes from the window server,
// before the host dispatches it. Set against what the plugin's view then gets,
// it tells which keys the host keeps.

#import <AppKit/AppKit.h>

#pragma clang diagnostic ignored "-Wnullable-to-nonnull-conversion"
#pragma clang diagnostic ignored "-Wswitch-enum"
#include "EventTap.h"

namespace
{
juce::String windowName (NSWindow* w, NSView* ours)
{
    if (w == nil) return "no window";
    juce::String s = juce::String::fromUTF8 (NSStringFromClass ([w class]).UTF8String);
    if (ours != nil && w == [ours window]) s = "PLUGIN " + s;
    if ([w isKeyWindow]) s << " key";
    if ([w isKindOfClass:[NSPanel class]]) s << " panel";
    if ([w parentWindow] != nil) s << " child-of-" << juce::String::fromUTF8 (NSStringFromClass ([[w parentWindow] class]).UTF8String);
    return s;
}

juce::String responder (NSWindow* w)
{
    if (w == nil || [w firstResponder] == nil) return "-";
    return juce::String::fromUTF8 (NSStringFromClass ([[w firstResponder] class]).UTF8String);
}

juce::String flags (NSEventModifierFlags f)
{
    juce::StringArray s;
    if (f & NSEventModifierFlagCommand) s.add ("cmd");
    if (f & NSEventModifierFlagControl) s.add ("ctrl");
    if (f & NSEventModifierFlagOption)  s.add ("alt");
    if (f & NSEventModifierFlagShift)   s.add ("shift");
    return s.isEmpty() ? juce::String ("-") : s.joinIntoString ("+");
}

juce::String chars (NSEvent* e)
{
    NSString* c = [e charactersIgnoringModifiers];
    if (c == nil || c.length == 0) return "''";
    juce::String hex;
    for (NSUInteger i = 0; i < c.length; ++i)
        hex << juce::String::toHexString ((int) [c characterAtIndex:i]) << " ";
    return "u+" + hex.trim();
}
} // namespace

void* installEventTap (void* pluginView, std::function<void (const juce::String&)> log)
{
    NSView* ours = (NSView*) pluginView;
    NSEventMask mask = NSEventMaskKeyDown | NSEventMaskKeyUp | NSEventMaskFlagsChanged | NSEventMaskScrollWheel;
    id monitor = [NSEvent addLocalMonitorForEventsMatchingMask:mask handler:^NSEvent* (NSEvent* e) {
        juce::String s ("APP ");
        switch (e.type)
        {
            case NSEventTypeKeyDown:
                s << "keydown vk " << (int) e.keyCode << " " << chars (e) << " mods " << flags (e.modifierFlags)
                  << (e.isARepeat ? " repeat" : "");
                break;
            case NSEventTypeKeyUp:
                s << "keyup   vk " << (int) e.keyCode << " " << chars (e) << " mods " << flags (e.modifierFlags);
                break;
            case NSEventTypeFlagsChanged:
                s << "flags   vk " << (int) e.keyCode << " mods " << flags (e.modifierFlags);
                break;
            case NSEventTypeScrollWheel:
                s << "scroll  dy " << juce::String (e.scrollingDeltaY, 3) << " dx " << juce::String (e.scrollingDeltaX, 3)
                  << (e.hasPreciseScrollingDeltas ? " precise" : " lines")
                  << " phase " << (int) e.phase << " momentum " << (int) e.momentumPhase;
                break;
            default: return e;
        }
        s << "  -> " << windowName (e.window, ours) << "  responder " << responder (e.window);
        log (s);
        return e;
    }];
    [monitor retain]; // built without ARC: hold the monitor until removeEventTap
    return (void*) monitor;
}

void removeEventTap (void* tap)
{
    if (tap == nullptr) return;
    id monitor = (id) tap;
    [NSEvent removeMonitor:monitor];
    [monitor release];
}

juce::String describeHostWindow (void* pluginView)
{
    NSView* v = (NSView*) pluginView;
    NSWindow* w = [v window];
    if (w == nil) return "not in a window yet";
    NSRect f = [w frame];
    juce::String s = windowName (w, nil);
    s << " " << (int) f.size.width << "x" << (int) f.size.height
      << " backing " << juce::String ((double) [w backingScaleFactor], 1)
      << " level " << (int) [w level]
      << " title '" << juce::String::fromUTF8 ([[w title] UTF8String]) << "'";
    return s;
}
