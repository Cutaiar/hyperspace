#pragma once

#include <juce_core/juce_core.h>

#include <array>
#include <optional>
#include <utility>

namespace hs
{
inline constexpr int kSlots = 32; // the lanes the engine takes from one client
inline constexpr int kPatches = 64;

/** The lanes are named by these, in every project alike, so a patch saved into
    the library with its slots mapped finds the same slots in the next project. */
inline constexpr const char* kClientName = "daw";
inline constexpr const char* kInstance = "main";

/** Lane of slot `slot` (from 0) as a route names it: ``control:daw-main.1``. */
juce::String laneOf (int slot);
/** The slot a route's source names, or -1. */
int slotOfLane (const juce::String& source);

/** What each slot moves: param ids (a person may route one lane to several). */
using SlotMap = std::array<juce::StringArray, kSlots>;

/** The slots a list of routes maps, as the engine's snapshot and a patch's text both hold them. */
SlotMap slotsOfRoutes (const juce::var& routes);
SlotMap slotsOfPatch (const juce::String& patchText);
bool anyMapped (const SlotMap&);
int countMapped (const SlotMap&);

/** One patch of the project's set. */
struct Patch
{
    juce::String name;
    juce::String text;    // what the engine's `patch_out` gave, handed back to `patch_in` as it is
    uint32_t driven = 0;  // the slots the host has moved in this patch: they alone act in it
};

/** The patches a DAW project holds. A patch's place never changes while it is
    in the set, and taking one out leaves its place empty, because the host's
    automation of the Patch parameter names places. */
struct PatchSet
{
    std::array<std::optional<Patch>, kPatches> places;
    int last = -1; // the place last loaded or added: the one a reopened project loads

    bool has (int place) const;
    int find (const juce::String& name) const; // -1: none
    int firstFree() const;                     // -1: full
    bool empty() const;

    juce::var toVar() const;
    static PatchSet fromVar (const juce::var&);
};

/** The routes that keep `donor`'s slots on the same params in a patch that has
    `live` mapped already: each (slot, param id) whose slot is free there and
    whose param `available` accepts, each param once. */
std::vector<std::pair<int, juce::String>> carried (const SlotMap& donor, const SlotMap& live,
                                                   const std::function<bool (const juce::String&)>& available);
} // namespace hs
