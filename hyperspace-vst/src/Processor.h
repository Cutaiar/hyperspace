#pragma once

#include "EngineLink.h"

#include <juce_audio_processors/juce_audio_processors.h>

namespace hs
{
/** One of the host's parameters. The list never changes, whatever patch is
    loaded, so nothing the host has recorded loses its parameter; a slot's name
    follows what it moves. */
class HostParameter : public juce::AudioProcessorParameterWithID
{
public:
    HostParameter (HostValue& v, const std::atomic<bool>& offlineNow, const juce::String& id, const juce::String& plain)
        : juce::AudioProcessorParameterWithID (juce::ParameterID { id, 1 }, plain), held (v), offline (offlineNow), said (plain) {}

    float getValue() const override { return (offline.load() ? held.rendered : held.live).load(); }
    void setValue (float v) override { held.hostSet (juce::jlimit (0.0f, 1.0f, v), offline.load()); }
    float getDefaultValue() const override { return 0.0f; }

    juce::String getName (int most) const override;
    /** True when `now` is not what it was. */
    bool rename (const juce::String& now);

    /** Put the host's control at `v` as a person's edit of it, without it being a move. */
    void place (float v);

protected:
    HostValue& held;
    const std::atomic<bool>& offline;

private:
    mutable juce::SpinLock lock;
    juce::String said;
};

class SlotParameter final : public HostParameter
{
public:
    SlotParameter (HostValue& v, const std::atomic<bool>& offlineNow, int slot);
    juce::String getText (float v, int most) const override;
    float getValueForText (const juce::String&) const override;
    /** The names of a choice's values; empty for a number. */
    void setChoices (const juce::StringArray&, bool toggle);

private:
    mutable juce::SpinLock choiceLock;
    juce::StringArray choices;
};

class PatchParameter final : public HostParameter
{
public:
    PatchParameter (HostValue& v, const std::atomic<bool>& offlineNow) : HostParameter (v, offlineNow, "patch", "Patch") {}
    int getNumSteps() const override { return kPatches + 1; }
    bool isDiscrete() const override { return true; }
    juce::String getText (float v, int most) const override;
    float getValueForText (const juce::String&) const override;
    void setPlaces (const std::vector<View::Place>&);

private:
    mutable juce::SpinLock placeLock;
    std::map<int, juce::String> places;
};

class Processor final : public juce::AudioProcessor, private EngineLink::Listener, private juce::AsyncUpdater
{
public:
    Processor();
    ~Processor() override;

    EngineLink& link() { return *engine; }
    SlotParameter& slot (int i) { return *slotParams[(size_t) i]; }
    PatchParameter& patch() { return *patchParam; }
    bool followsTempo() const { return values.followTempo.load(); }
    void followTempo (bool);
    /** Load the set's patch at `place` as the host's Patch parameter would. */
    void choosePatch (int place);

    void prepareToPlay (double, int) override { engine->start(); }
    void releaseResources() override {}
    /** An offline render moves nothing: Hyperspace is live, and the render is not. */
    void setNonRealtime (bool) noexcept override;
    bool isBusesLayoutSupported (const BusesLayout&) const override;
    void processBlock (juce::AudioBuffer<float>&, juce::MidiBuffer&) override { readPlayHead(); } // the sound passes through
    void processBlock (juce::AudioBuffer<double>&, juce::MidiBuffer&) override { readPlayHead(); }
    void processBlockBypassed (juce::AudioBuffer<float>&, juce::MidiBuffer&) override { readPlayHead(); }
    void processBlockBypassed (juce::AudioBuffer<double>&, juce::MidiBuffer&) override { readPlayHead(); }
    bool supportsDoublePrecisionProcessing() const override { return true; }

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }

    const juce::String getName() const override { return "Hyperspace"; }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const juce::String getProgramName (int) override { return {}; }
    void changeProgramName (int, const juce::String&) override {}

    void getStateInformation (juce::MemoryBlock&) override;
    void setStateInformation (const void*, int) override;

private:
    void readPlayHead();
    void namesChanged() override;
    void stateChanged() override;
    void slotMapped (int slot, float norm) override;
    void patchPlaced (int place) override;
    void handleAsyncUpdate() override;

    HostValues values;
    std::array<SlotParameter*, kSlots> slotParams {};
    PatchParameter* patchParam = nullptr;

    std::atomic<bool> namesDue { false }, stateDue { false };
    std::mutex dueLock;
    std::vector<std::pair<int, float>> seeds; // slots mapped, waiting for the message thread
    int placed = -1;

    std::unique_ptr<EngineLink> engine; // last: its thread is gone before what it writes to
};
} // namespace hs
