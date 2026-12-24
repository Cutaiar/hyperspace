#include "PatchSet.h"

namespace hs
{
static juce::String lanePrefix()
{
    return juce::String ("control:") + kClientName + "-" + kInstance + ".";
}

juce::String laneOf (int slot) { return lanePrefix() + juce::String (slot + 1); }

int slotOfLane (const juce::String& source)
{
    const auto prefix = lanePrefix();
    if (! source.startsWith (prefix))
        return -1;
    const auto n = source.substring (prefix.length());
    if (n.isEmpty() || ! n.containsOnly ("0123456789"))
        return -1;
    const int slot = n.getIntValue() - 1;
    return juce::isPositiveAndBelow (slot, kSlots) ? slot : -1;
}

SlotMap slotsOfRoutes (const juce::var& routes)
{
    SlotMap out;
    if (auto* rows = routes.getArray())
        for (auto& row : *rows)
        {
            const int slot = slotOfLane (row["source"].toString());
            if (slot >= 0)
                out[(size_t) slot].addIfNotAlreadyThere (row["target"].toString());
        }
    return out;
}

SlotMap slotsOfPatch (const juce::String& text) { return slotsOfRoutes (juce::JSON::parse (text)["routes"]); }

int countMapped (const SlotMap& m)
{
    int n = 0;
    for (auto& ids : m)
        n += ids.size();
    return n;
}

bool anyMapped (const SlotMap& m) { return countMapped (m) > 0; }

bool PatchSet::has (int place) const
{
    return juce::isPositiveAndBelow (place, kPatches) && places[(size_t) place].has_value();
}

int PatchSet::find (const juce::String& name) const
{
    for (int i = 0; i < kPatches; ++i)
        if (has (i) && places[(size_t) i]->name == name)
            return i;
    return -1;
}

int PatchSet::firstFree() const
{
    for (int i = 0; i < kPatches; ++i)
        if (! has (i))
            return i;
    return -1;
}

bool PatchSet::empty() const
{
    for (auto& p : places)
        if (p.has_value())
            return false;
    return true;
}

juce::var PatchSet::toVar() const
{
    juce::Array<juce::var> list;
    for (int i = 0; i < kPatches; ++i)
        if (auto& p = places[(size_t) i])
        {
            auto* o = new juce::DynamicObject();
            o->setProperty ("place", i);
            o->setProperty ("name", p->name);
            o->setProperty ("patch", p->text);
            o->setProperty ("driven", (juce::int64) p->driven);
            list.add (juce::var (o));
        }
    auto* o = new juce::DynamicObject();
    o->setProperty ("patches", list);
    o->setProperty ("last", last);
    return juce::var (o);
}

PatchSet PatchSet::fromVar (const juce::var& v)
{
    PatchSet out;
    if (auto* list = v["patches"].getArray())
        for (auto& row : *list)
        {
            const int place = row.getProperty ("place", -1);
            Patch p { row["name"].toString(), row["patch"].toString(),
                      (uint32_t) (juce::int64) row.getProperty ("driven", 0) };
            if (juce::isPositiveAndBelow (place, kPatches) && p.name.isNotEmpty() && p.text.isNotEmpty())
                out.places[(size_t) place] = std::move (p);
        }
    const int last = v.getProperty ("last", -1);
    out.last = out.has (last) ? last : -1;
    return out;
}

std::vector<std::pair<int, juce::String>> carried (const SlotMap& donor, const SlotMap& live,
                                                   const std::function<bool (const juce::String&)>& available)
{
    juce::StringArray taken;
    for (auto& ids : live)
        taken.addArray (ids);
    std::vector<std::pair<int, juce::String>> out;
    for (int slot = 0; slot < kSlots; ++slot)
    {
        if (! live[(size_t) slot].isEmpty())
            continue;
        for (auto& id : donor[(size_t) slot])
            if (! taken.contains (id) && available (id))
            {
                out.emplace_back (slot, id);
                taken.add (id);
            }
    }
    return out;
}
} // namespace hs
