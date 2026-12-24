#include "Processor.h"

#include "Editor.h"

namespace hs
{
static constexpr int kStateVersion = 1;

juce::String HostParameter::getName (int most) const
{
    const juce::SpinLock::ScopedLockType guard (lock);
    return said.substring (0, most);
}

bool HostParameter::rename (const juce::String& now)
{
    const juce::SpinLock::ScopedLockType guard (lock);
    if (said == now)
        return false;
    said = now;
    return true;
}

void HostParameter::place (float v)
{
    held.rest (v); // first, so `setValue` finds it there and counts no move
    beginChangeGesture();
    setValueNotifyingHost (v);
    endChangeGesture();
}

SlotParameter::SlotParameter (HostValue& v, const std::atomic<bool>& offlineNow, int slot)
    : HostParameter (v, offlineNow, "slot" + juce::String (slot + 1).paddedLeft ('0', 2), "Slot " + juce::String (slot + 1)) {}

juce::String SlotParameter::getText (float v, int most) const
{
    const juce::SpinLock::ScopedLockType guard (choiceLock);
    if (choices.size() > 1)
        return choices[juce::roundToInt (v * (float) (choices.size() - 1))].substring (0, most);
    return (juce::String (v * 100.0f, 1) + "%").substring (0, most);
}

float SlotParameter::getValueForText (const juce::String& t) const
{
    const juce::SpinLock::ScopedLockType guard (choiceLock);
    if (const int at = choices.indexOf (t.trim(), true); at >= 0 && choices.size() > 1)
        return (float) at / (float) (choices.size() - 1);
    return juce::jlimit (0.0f, 1.0f, t.retainCharacters ("0123456789.").getFloatValue() / 100.0f);
}

void SlotParameter::setChoices (const juce::StringArray& names, bool toggle)
{
    const juce::SpinLock::ScopedLockType guard (choiceLock);
    choices = toggle ? juce::StringArray { "Off", "On" } : names;
}

juce::String PatchParameter::getText (float v, int most) const
{
    const int at = placeOfValue (v);
    if (at < 0)
        return "-";
    const juce::SpinLock::ScopedLockType guard (placeLock);
    const auto it = places.find (at);
    const auto number = juce::String (at + 1);
    return (it == places.end() ? number + " (empty)" : number + " " + it->second).substring (0, most);
}

float PatchParameter::getValueForText (const juce::String& t) const
{
    return valueOfPlace (juce::jlimit (0, kPatches, t.getIntValue()) - 1);
}

void PatchParameter::setPlaces (const std::vector<View::Place>& now)
{
    std::map<int, juce::String> next;
    for (auto& p : now)
        next[p.place] = p.name;
    const juce::SpinLock::ScopedLockType guard (placeLock);
    places.swap (next);
}

Processor::Processor()
    : AudioProcessor (BusesProperties()
                          .withInput ("Input", juce::AudioChannelSet::stereo())
                          .withOutput ("Output", juce::AudioChannelSet::stereo()))
{
    addParameter (patchParam = new PatchParameter (values.patch, values.offline));
    for (int i = 0; i < kSlots; ++i)
        addParameter (slotParams[(size_t) i] = new SlotParameter (values.slots[(size_t) i], values.offline, i));
    engine = std::make_unique<EngineLink> (values, static_cast<EngineLink::Listener&> (*this));
}

Processor::~Processor()
{
    engine.reset();
    cancelPendingUpdate();
}

bool Processor::isBusesLayoutSupported (const BusesLayout& l) const
{
    const auto in = l.getMainInputChannelSet(), out = l.getMainOutputChannelSet();
    return in == out && (out == juce::AudioChannelSet::stereo() || out == juce::AudioChannelSet::mono());
}

juce::AudioProcessorEditor* Processor::createEditor()
{
    engine->start();
    return new Editor (*this);
}

void Processor::setNonRealtime (bool now) noexcept
{
    values.offline.store (now);
    AudioProcessor::setNonRealtime (now);
}

void Processor::choosePatch (int place)
{
    const float v = valueOfPlace (place);
    patchParam->beginChangeGesture();
    patchParam->setValueNotifyingHost (v);
    patchParam->endChangeGesture();
    engine->loadPatch (place); // the parameter may stand there already, another patch having been loaded on the panel
}

// ---- the project's state ----

void Processor::getStateInformation (juce::MemoryBlock& out)
{
    auto* o = new juce::DynamicObject();
    const juce::var state (o);
    juce::Array<juce::var> slots;
    for (auto& s : values.slots)
        slots.add (s.value.load());
    o->setProperty ("version", kStateVersion);
    o->setProperty ("set", engine->patchSet().toVar());
    o->setProperty ("slots", slots);
    o->setProperty ("patch", values.patch.value.load());
    const auto text = juce::JSON::toString (state, true).toStdString();
    out.replaceAll (text.data(), text.size());
}

void Processor::setStateInformation (const void* data, int size)
{
    const auto state = juce::JSON::parse (juce::String::fromUTF8 (static_cast<const char*> (data), size));
    if (! state.isObject() || (int) state["version"] < 1)
        return;
    if (auto* slots = state["slots"].getArray())
        for (int i = 0; i < juce::jmin (kSlots, slots->size()); ++i)
            values.slots[(size_t) i].rest (juce::jlimit (0.0f, 1.0f, (float) (*slots)[i]));
    values.patch.rest (juce::jlimit (0.0f, 1.0f, (float) state["patch"]));
    engine->openProject (PatchSet::fromVar (state["set"]));
    namesChanged();
}

// ---- the link's news, taken to the message thread ----

void Processor::namesChanged()
{
    namesDue = true;
    triggerAsyncUpdate();
}

void Processor::stateChanged()
{
    stateDue = true;
    triggerAsyncUpdate();
}

void Processor::slotMapped (int slot, float norm)
{
    {
        const std::scoped_lock held (dueLock);
        seeds.emplace_back (slot, norm);
    }
    namesChanged();
}

void Processor::patchPlaced (int place)
{
    const std::scoped_lock held (dueLock);
    placed = place;
}

void Processor::handleAsyncUpdate()
{
    std::vector<std::pair<int, float>> mapped;
    int at = -1;
    {
        const std::scoped_lock held (dueLock);
        mapped.swap (seeds);
        at = std::exchange (placed, -1);
    }
    bool renamed = false;
    if (namesDue.exchange (false))
    {
        const auto v = engine->view();
        for (int i = 0; i < kSlots; ++i)
        {
            auto& s = v.slots[(size_t) i];
            auto& p = *slotParams[(size_t) i];
            const auto number = juce::String (i + 1);
            renamed |= p.rename (s.present ? number + " " + s.label : "Slot " + number);
            p.setChoices (s.choices, s.kind == "toggle");
        }
        patchParam->setPlaces (v.places);
    }
    for (auto& [slot, norm] : mapped)
        slotParams[(size_t) slot]->place (norm);
    if (at >= 0)
        patchParam->place (valueOfPlace (at));
    const bool saved = stateDue.exchange (false);
    if (renamed || saved)
        updateHostDisplay (ChangeDetails {}.withParameterInfoChanged (renamed).withNonParameterStateChanged (saved));
}
} // namespace hs

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new hs::Processor(); }
