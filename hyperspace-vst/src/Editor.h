#pragma once

#include "Processor.h"

#include <juce_gui_basics/juce_gui_basics.h>

namespace hs
{
/** Opens the host's own menu for a parameter at the mouse; false when the host has none. */
using HostMenu = std::function<bool (const juce::AudioProcessorParameter&)>;

/** One slot: a knob, a switch or a choice, as the param it moves asks for. Its
    control is moved, its name clicked to choose what it moves, and a right
    click anywhere on it is the host's. */
class SlotCell final : public juce::Component, public juce::SettableTooltipClient
{
public:
    SlotCell (Processor&, int slot);
    void show (const View::Slot&, bool live);

    std::function<void (int)> onPick;
    HostMenu hostMenu;

    void paint (juce::Graphics&) override;
    void mouseDown (const juce::MouseEvent&) override;
    void mouseDrag (const juce::MouseEvent&) override;
    void mouseUp (const juce::MouseEvent&) override;
    void mouseMove (const juce::MouseEvent&) override;

private:
    /** Where each part is drawn, and so where it is clicked. */
    struct Parts
    {
        juce::Rectangle<float> frame, number, control, name, value;
    };
    Parts parts() const;
    /** Whether a click at `at` chooses what the slot moves: anywhere on an empty one, all but the control of another. */
    bool picksAt (juce::Point<int> at) const;
    float shown() const;

    Processor& processor;
    const int slot;
    View::Slot now;
    bool live = false, dragging = false, picking = false;
    float from = 0;
};

/** The params a slot may be mapped to, found by typing; ahead of them, until
    something is typed, what else a slot in use can do. */
class Picker final : public juce::Component, private juce::ListBoxModel, private juce::TextEditor::Listener
{
public:
    explicit Picker (Processor&);
    void open (int slot, const View&);
    void close();

    void paint (juce::Graphics&) override;
    void resized() override;
    void mouseDown (const juce::MouseEvent&) override;

private:
    enum class Act { clear, letGo };

    int getNumRows() override { return (int) (acts.size() + hits.size()); }
    void paintListBoxItem (int, juce::Graphics&, int, int, bool) override;
    void listBoxItemClicked (int row, const juce::MouseEvent&) override { choose (row); }
    void returnKeyPressed (int row) override { choose (row); }
    void textEditorTextChanged (juce::TextEditor&) override { filter(); }
    void textEditorReturnKeyPressed (juce::TextEditor&) override { choose (list.getSelectedRow()); }
    void textEditorEscapeKeyPressed (juce::TextEditor&) override { close(); }
    void filter();
    void choose (int row);
    juce::Rectangle<int> panel() const;

    Processor& processor;
    int slot = 0;
    bool used = false, driven = false; // the slot moves something; the DAW holds it in this patch
    std::vector<Act> acts;
    std::shared_ptr<const Catalog> catalog;
    std::map<juce::String, juce::String> owners;
    std::map<juce::String, int> slotOf;
    std::vector<size_t> hits;
    juce::TextEditor search;
    juce::ListBox list;
};

/** The project's patches, the loaded one marked. The one under the mouse has a
    cross that takes it out of the set, asked twice since its copy goes with it;
    a right click is the host's, for the Patch parameter. */
class SetList final : public juce::Component, private juce::ListBoxModel
{
public:
    explicit SetList (Processor&);
    void show (const View&);
    void resized() override { list.setBounds (getLocalBounds()); }
    void mouseMove (const juce::MouseEvent&) override;
    void mouseExit (const juce::MouseEvent&) override;

    HostMenu hostMenu;

private:
    int getNumRows() override { return (int) places.size(); }
    void paintListBoxItem (int, juce::Graphics&, int, int, bool) override;
    void listBoxItemClicked (int, const juce::MouseEvent&) override;
    void backgroundClicked (const juce::MouseEvent&) override;
    void hover (int place);

    Processor& processor;
    std::vector<View::Place> places;
    int current = -1, loading = -1;
    int hovered = -1, asked = -1; // places: under the mouse; its cross pressed once
    juce::ListBox list;
};

class Editor final : public juce::AudioProcessorEditor, private juce::Timer
{
public:
    explicit Editor (Processor&);

    void paint (juce::Graphics&) override;
    void resized() override;
    /** Draw what the link holds now. */
    void refresh();
    void pick (int slot);

private:
    void timerCallback() override;
    bool openHostMenu (const juce::AudioProcessorParameter&);

    Processor& processor;
    std::shared_ptr<juce::HostProvidedContextMenu> hostsMenu; // kept while the host may still show it
    View view;
    uint32_t drawn = 0;
    SetList setList;
    juce::TextButton add, takeOver;
    std::vector<std::unique_ptr<SlotCell>> cells;
    Picker picker;
    juce::TooltipWindow tips { this, 600 };
};
} // namespace hs
