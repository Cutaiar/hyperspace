#pragma once

#include "Processor.h"

#include <juce_gui_basics/juce_gui_basics.h>

namespace hs
{
/** One slot: a knob, a switch or a choice, as the param it moves asks for. */
class SlotCell final : public juce::Component, public juce::SettableTooltipClient
{
public:
    SlotCell (Processor&, int slot);
    void show (const View::Slot&, bool live);

    std::function<void (int)> onPick;

    void paint (juce::Graphics&) override;
    void mouseDown (const juce::MouseEvent&) override;
    void mouseDrag (const juce::MouseEvent&) override;
    void mouseUp (const juce::MouseEvent&) override;

private:
    float shown() const;
    void menu();
    void endGesture();

    Processor& processor;
    const int slot;
    View::Slot now;
    bool live = false, dragging = false;
    float from = 0;
};

/** The params a slot may be mapped to, found by typing. */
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
    int getNumRows() override { return (int) hits.size(); }
    void paintListBoxItem (int, juce::Graphics&, int, int, bool) override;
    void listBoxItemClicked (int row, const juce::MouseEvent&) override { choose (row); }
    void returnKeyPressed (int row) override { choose (row); }
    void textEditorTextChanged (juce::TextEditor&) override { filter(); }
    void textEditorReturnKeyPressed (juce::TextEditor&) override { choose (juce::jmax (0, list.getSelectedRow())); }
    void textEditorEscapeKeyPressed (juce::TextEditor&) override { close(); }
    void filter();
    void choose (int row);
    juce::Rectangle<int> panel() const;

    Processor& processor;
    int slot = 0;
    std::shared_ptr<const Catalog> catalog;
    std::map<juce::String, juce::String> owners;
    std::map<juce::String, int> slotOf;
    std::vector<size_t> hits;
    juce::TextEditor search;
    juce::ListBox list;
};

/** The project's patches, the loaded one marked. */
class SetList final : public juce::Component, private juce::ListBoxModel
{
public:
    explicit SetList (Processor&);
    void show (const View&);
    void resized() override { list.setBounds (getLocalBounds()); }

private:
    int getNumRows() override { return (int) places.size(); }
    void paintListBoxItem (int, juce::Graphics&, int, int, bool) override;
    void listBoxItemClicked (int, const juce::MouseEvent&) override;

    Processor& processor;
    std::vector<View::Place> places;
    int current = -1, loading = -1;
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

    Processor& processor;
    View view;
    uint32_t drawn = 0;
    SetList setList;
    juce::TextButton add, takeOver;
    std::vector<std::unique_ptr<SlotCell>> cells;
    Picker picker;
    juce::TooltipWindow tips { this, 600 };
};
} // namespace hs
