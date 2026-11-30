#pragma once

#include <functional>
#include <juce_core/juce_core.h>

// Starts logging every key, modifier and wheel event the host application
// receives, with the window it is bound for; returns a handle for removeEventTap.
void* installEventTap (void* pluginView, std::function<void (const juce::String&)> log);
void removeEventTap (void* tap);

// The window the plugin's view sits in: its class, size, backing scale, level, title.
juce::String describeHostWindow (void* pluginView);
