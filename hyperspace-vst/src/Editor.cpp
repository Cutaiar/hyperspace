#include "Editor.h"

namespace hs
{
namespace colour
{
static const juce::Colour ground { 0xff121316 }, raised { 0xff1b1d22 }, line { 0xff2b2e36 }, dim { 0xff7d828e },
    words { 0xffdfe2e8 }, accent { 0xff6fd3ff }, ring { 0xffffb45c }, good { 0xff62d08a }, bad { 0xffff7a6b };
}

static juce::Font font (float size, bool bold = false)
{
    return juce::Font (juce::FontOptions (size, bold ? juce::Font::bold : juce::Font::plain));
}

static constexpr int kColumns = 8, kHead = 48, kFoot = 26, kSide = 196;

// ---- a slot ----

SlotCell::SlotCell (Processor& p, int i) : processor (p), slot (i) {}

void SlotCell::show (const View::Slot& s, bool isLive)
{
    now = s;
    live = isLive;
    juce::String tip;
    if (s.ids.isEmpty())
        tip = "Click to choose what this slot moves";
    else if (! s.present)
        tip = s.ids[0] + " is not in this patch";
    else
        tip = s.ids.joinIntoString (", ") + (s.driven ? "\nThe DAW is moving it in this patch" : "\nAt the patch's own value until the DAW moves it");
    setTooltip (tip);
    repaint();
}

float SlotCell::shown() const { return now.driven || now.ids.isEmpty() ? processor.slot (slot).getValue() : now.norm; }

void SlotCell::paint (juce::Graphics& g)
{
    auto area = getLocalBounds().toFloat().reduced (3.0f);
    const bool empty = now.ids.isEmpty(), on = live && now.present;
    g.setColour (empty ? colour::ground : colour::raised);
    g.fillRoundedRectangle (area, 5.0f);
    g.setColour (now.driven && ! empty ? colour::accent.withAlpha (0.55f) : colour::line);
    g.drawRoundedRectangle (area.reduced (0.5f), 5.0f, 1.0f);

    auto inside = area.reduced (5.0f, 4.0f);
    auto top = inside.removeFromTop (12.0f);
    g.setColour (colour::dim);
    g.setFont (font (10.0f));
    g.drawText (juce::String (slot + 1), top, juce::Justification::centredLeft);
    if (empty)
    {
        g.setFont (font (22.0f));
        g.setColour (colour::dim.withAlpha (live ? 0.7f : 0.25f));
        g.drawText ("+", inside, juce::Justification::centred);
        return;
    }
    g.drawText (now.group, top.withTrimmedLeft (16.0f), juce::Justification::centredRight, true);

    auto value = inside.removeFromBottom (13.0f);
    auto name = inside.removeFromBottom (25.0f);
    g.setColour (on ? colour::words : colour::dim);
    g.setFont (font (11.5f));
    g.drawFittedText (now.label, name.toNearestInt(), juce::Justification::centred, 2, 0.9f);
    g.setColour (now.driven ? colour::accent : colour::dim);
    g.setFont (font (11.0f));
    g.drawText (now.ids.size() > 1 ? now.text + "  +" + juce::String (now.ids.size() - 1) : now.text, value, juce::Justification::centred, true);

    const float v = shown();
    const auto tint = (now.driven ? colour::accent : colour::words).withAlpha (on ? 1.0f : 0.3f);
    if (now.kind == "toggle" || now.kind == "trigger")
    {
        const auto box = inside.withSizeKeepingCentre (34.0f, 18.0f);
        const bool lit = v >= 0.5f;
        g.setColour (lit ? tint : colour::line);
        g.fillRoundedRectangle (box, now.kind == "toggle" ? 9.0f : 4.0f);
        if (now.kind == "toggle")
        {
            g.setColour (lit ? colour::ground : colour::dim);
            g.fillEllipse (box.withWidth (18.0f).translated (lit ? 16.0f : 0.0f, 0.0f).reduced (3.0f));
        }
        return;
    }
    const float size = juce::jmin (inside.getWidth(), inside.getHeight()) - 4.0f;
    const auto knob = inside.withSizeKeepingCentre (size, size);
    const float start = juce::MathConstants<float>::pi * 1.25f, sweep = juce::MathConstants<float>::pi * 1.5f, r = size * 0.5f;
    const auto arc = [&] (float a, float b, float radius) {
        juce::Path p;
        p.addCentredArc (knob.getCentreX(), knob.getCentreY(), radius, radius, 0.0f, start + sweep * a, start + sweep * b, true);
        return p;
    };
    const juce::PathStrokeType stroke (3.0f, juce::PathStrokeType::curved, juce::PathStrokeType::rounded);
    g.setColour (colour::line);
    g.strokePath (arc (0.0f, 1.0f, r - 2.0f), stroke);
    g.setColour (tint);
    if (v > 0.001f)
        g.strokePath (arc (0.0f, v, r - 2.0f), stroke);
    if (on && now.modulated)
    {
        const float a = start + sweep * juce::jlimit (0.0f, 1.0f, now.eff);
        const auto dot = knob.getCentre().getPointOnCircumference (r - 2.0f, a);
        g.setColour (colour::ring);
        g.fillEllipse (juce::Rectangle<float> (5.0f, 5.0f).withCentre (dot));
    }
    const auto tip = knob.getCentre().getPointOnCircumference (r * 0.55f, start + sweep * v);
    g.setColour (tint);
    g.drawLine ({ knob.getCentre(), tip }, 2.0f);
}

void SlotCell::menu()
{
    juce::PopupMenu m;
    const bool mapped = ! now.ids.isEmpty();
    m.addItem (1, mapped ? "Change..." : "Choose what it moves...", live);
    m.addItem (2, "Clear", live && mapped);
    m.addSeparator();
    m.addItem (3, "Let go: the patch's own value", mapped && now.driven);
    m.addItem (4, "Take hold at the DAW's value", mapped && ! now.driven);
    m.showMenuAsync (juce::PopupMenu::Options().withTargetComponent (this), [safe = SafePointer (this)] (int picked) {
        if (safe == nullptr)
            return;
        auto& link = safe->processor.link();
        if (picked == 1 && safe->onPick)
            safe->onPick (safe->slot);
        else if (picked == 2)
            link.unmap (safe->slot);
        else if (picked == 3 || picked == 4)
            link.setDriven (safe->slot, picked == 4);
    });
}

void SlotCell::mouseDown (const juce::MouseEvent& e)
{
    if (e.mods.isPopupMenu())
    {
        menu();
        return;
    }
    if (now.kind == "toggle" || now.kind == "trigger")
    {
        auto& p = processor.slot (slot);
        dragging = true;
        p.beginChangeGesture();
        p.setValueNotifyingHost (now.kind == "trigger" || shown() < 0.5f ? 1.0f : 0.0f);
    }
    else
        from = shown();
}

void SlotCell::mouseDrag (const juce::MouseEvent& e)
{
    if (e.mods.isPopupMenu() || now.kind == "toggle" || now.kind == "trigger")
        return;
    auto& p = processor.slot (slot);
    if (! dragging)
    {
        if (e.getDistanceFromDragStart() < 3)
            return;
        dragging = true;
        p.beginChangeGesture();
    }
    const float travel = (float) (e.getDistanceFromDragStartX() - e.getDistanceFromDragStartY());
    p.setValueNotifyingHost (juce::jlimit (0.0f, 1.0f, from + travel / (e.mods.isShiftDown() ? 1200.0f : 180.0f)));
    repaint();
}

void SlotCell::mouseUp (const juce::MouseEvent& e)
{
    if (dragging)
    {
        if (now.kind == "trigger")
            processor.slot (slot).setValueNotifyingHost (0.0f);
        processor.slot (slot).endChangeGesture();
        dragging = false;
    }
    else if (now.ids.isEmpty() && ! e.mods.isPopupMenu() && onPick)
        onPick (slot);
}

// ---- choosing a param ----

Picker::Picker (Processor& p) : processor (p), list ({}, this)
{
    search.setTextToShowWhenEmpty ("Search the patch's params", colour::dim);
    search.setFont (font (15.0f));
    search.setColour (juce::TextEditor::backgroundColourId, colour::ground);
    search.setColour (juce::TextEditor::outlineColourId, colour::line);
    search.setColour (juce::TextEditor::textColourId, colour::words);
    search.addListener (this);
    list.setRowHeight (24);
    list.setColour (juce::ListBox::backgroundColourId, colour::raised);
    addAndMakeVisible (search);
    addAndMakeVisible (list);
    setVisible (false);
}

void Picker::open (int i, const View& v)
{
    slot = i;
    catalog = v.catalog;
    owners = v.owners;
    slotOf.clear();
    for (int k = 0; k < kSlots; ++k)
        for (auto& id : v.slots[(size_t) k].ids)
            slotOf[id] = k;
    search.clear();
    filter();
    setVisible (true);
    toFront (true);
    if (search.isShowing())
        search.grabKeyboardFocus();
}

void Picker::close() { setVisible (false); }

void Picker::filter()
{
    hits.clear();
    const auto wanted = juce::StringArray::fromTokens (search.getText(), " ", {});
    if (catalog != nullptr)
        for (size_t i = 0; i < catalog->size(); ++i)
        {
            auto& p = (*catalog)[i];
            const auto all = p.label + " " + p.group + " " + p.id;
            bool hit = true;
            for (auto& w : wanted)
                hit = hit && all.containsIgnoreCase (w);
            if (hit)
                hits.push_back (i);
        }
    list.updateContent();
    list.selectRow (0);
    list.repaint();
}

void Picker::choose (int row)
{
    if (! juce::isPositiveAndBelow (row, (int) hits.size()))
        return;
    processor.link().map (slot, (*catalog)[hits[(size_t) row]].id);
    close();
}

juce::Rectangle<int> Picker::panel() const { return getLocalBounds().withSizeKeepingCentre (juce::jmin (560, getWidth() - 40), getHeight() - 60); }

void Picker::paint (juce::Graphics& g)
{
    g.fillAll (juce::Colours::black.withAlpha (0.55f));
    const auto box = panel().toFloat();
    g.setColour (colour::raised);
    g.fillRoundedRectangle (box, 7.0f);
    g.setColour (colour::line);
    g.drawRoundedRectangle (box, 7.0f, 1.0f);
    g.setColour (colour::words);
    g.setFont (font (14.0f, true));
    g.drawText ("Slot " + juce::String (slot + 1) + " moves", panel().reduced (14, 10).removeFromTop (20), juce::Justification::centredLeft);
}

void Picker::resized()
{
    auto area = panel().reduced (14, 10);
    area.removeFromTop (26);
    search.setBounds (area.removeFromTop (28));
    area.removeFromTop (8);
    list.setBounds (area);
}

void Picker::mouseDown (const juce::MouseEvent& e)
{
    if (! panel().contains (e.getPosition()))
        close();
}

void Picker::paintListBoxItem (int row, juce::Graphics& g, int w, int h, bool selected)
{
    if (! juce::isPositiveAndBelow (row, (int) hits.size()))
        return;
    auto& p = (*catalog)[hits[(size_t) row]];
    if (selected)
        g.fillAll (colour::line);
    auto area = juce::Rectangle<int> (w, h).reduced (8, 0);
    const auto owner = owners.find (p.id);
    const auto taken = slotOf.find (p.id);
    juce::String right = p.id;
    if (taken != slotOf.end())
        right = "on slot " + juce::String (taken->second + 1);
    else if (owner != owners.end())
        right = "moved by " + owner->second;
    g.setFont (font (12.0f));
    g.setColour (owner != owners.end() ? colour::ring : colour::dim);
    g.drawText (right, area.removeFromRight (w * 2 / 5), juce::Justification::centredRight, true);
    g.setColour (colour::words);
    g.setFont (font (13.0f));
    g.drawText (p.label, area, juce::Justification::centredLeft, true);
}

// ---- the set ----

SetList::SetList (Processor& p) : processor (p), list ({}, this)
{
    list.setRowHeight (26);
    list.setColour (juce::ListBox::backgroundColourId, colour::ground);
    addAndMakeVisible (list);
}

void SetList::show (const View& v)
{
    places = v.places;
    current = v.current;
    loading = v.loading;
    list.updateContent();
    list.repaint();
}

void SetList::paintListBoxItem (int row, juce::Graphics& g, int w, int h, bool)
{
    if (! juce::isPositiveAndBelow (row, (int) places.size()))
        return;
    auto& p = places[(size_t) row];
    const bool here = p.place == current;
    auto area = juce::Rectangle<int> (w, h).reduced (4, 2);
    if (here || p.place == loading)
    {
        g.setColour (here ? colour::accent.withAlpha (0.18f) : colour::line);
        g.fillRoundedRectangle (area.toFloat(), 4.0f);
    }
    area.reduce (6, 0);
    g.setFont (font (11.0f));
    g.setColour (colour::dim);
    g.drawText (juce::String (p.place + 1), area.removeFromLeft (20), juce::Justification::centredLeft);
    g.setFont (font (13.0f));
    g.setColour (here ? colour::accent : colour::words);
    g.drawText (p.name.fromLastOccurrenceOf ("/", false, false), area, juce::Justification::centredLeft, true);
}

void SetList::listBoxItemClicked (int row, const juce::MouseEvent& e)
{
    if (! juce::isPositiveAndBelow (row, (int) places.size()))
        return;
    const auto p = places[(size_t) row];
    if (! e.mods.isPopupMenu())
    {
        processor.choosePatch (p.place);
        return;
    }
    juce::PopupMenu m;
    m.addItem (1, "Take out of the set");
    m.showMenuAsync (juce::PopupMenu::Options(), [safe = SafePointer (this), place = p.place] (int picked) {
        if (safe != nullptr && picked == 1)
            safe->processor.link().removePatch (place);
    });
}

// ---- the window ----

Editor::Editor (Processor& p) : AudioProcessorEditor (p), processor (p), setList (p), picker (p)
{
    setLookAndFeel (nullptr);
    addAndMakeVisible (setList);
    for (int i = 0; i < kSlots; ++i)
    {
        cells.push_back (std::make_unique<SlotCell> (p, i));
        cells.back()->onPick = [this] (int slot) { pick (slot); };
        addAndMakeVisible (*cells.back());
    }
    for (auto* b : { &add, &takeOver })
    {
        b->setColour (juce::TextButton::buttonColourId, colour::raised);
        b->setColour (juce::TextButton::textColourOffId, colour::words);
        addAndMakeVisible (*b);
    }
    add.onClick = [this] { processor.link().addPatch(); };
    takeOver.setButtonText ("Use this one");
    takeOver.onClick = [this] { processor.link().takeOver(); };
    addChildComponent (picker);
    setResizable (true, true);
    setResizeLimits (760, 460, 1800, 1200);
    setSize (920, 560);
    refresh();
    startTimerHz (30);
}

void Editor::pick (int slot)
{
    if (view.link == View::Link::live && view.catalog != nullptr)
        picker.open (slot, view);
}

void Editor::timerCallback()
{
    if (processor.link().viewSerial() != drawn)
        refresh();
}

void Editor::refresh()
{
    drawn = processor.link().viewSerial();
    view = processor.link().view();
    const bool live = view.link == View::Link::live;
    for (int i = 0; i < kSlots; ++i)
        cells[(size_t) i]->show (view.slots[(size_t) i], live);
    setList.show (view);
    add.setButtonText (view.sameNameInSet && view.current < 0 ? "Update in the set" : "Add this patch");
    add.setVisible (live && view.current < 0 && view.loading < 0 && view.patch.isNotEmpty());
    takeOver.setVisible (view.link == View::Link::idle);
    repaint();
}

void Editor::paint (juce::Graphics& g)
{
    g.fillAll (colour::ground);
    auto area = getLocalBounds();
    auto head = area.removeFromTop (kHead);
    auto foot = area.removeFromBottom (kFoot);
    g.setColour (colour::line);
    g.drawHorizontalLine (kHead - 1, 0.0f, (float) getWidth());
    g.drawHorizontalLine (foot.getY(), 0.0f, (float) getWidth());
    g.drawVerticalLine (kSide, (float) kHead, (float) foot.getY());

    const bool live = view.link == View::Link::live;
    head.reduce (14, 0);
    g.setColour (live ? colour::good : view.link == View::Link::idle ? colour::ring : colour::bad);
    g.fillEllipse (head.removeFromLeft (9).toFloat().withSizeKeepingCentre (9.0f, 9.0f));
    head.removeFromLeft (10);
    g.setColour (colour::words);
    g.setFont (font (18.0f, true));
    const auto title = live ? view.patch + (view.dirty ? " *" : "") : juce::String ("Hyperspace");
    g.drawText (title, head, juce::Justification::centredLeft, true);
    g.setColour (colour::dim);
    g.setFont (font (12.0f));
    if (live)
        g.drawText (view.loading >= 0 ? "loading..." : view.current >= 0 ? "patch " + juce::String (view.current + 1) + " of this project" : "not in this project",
                    head, juce::Justification::centredRight);

    auto side = area.removeFromLeft (kSide).reduced (12, 8);
    g.setFont (font (11.0f, true));
    g.drawText ("PATCHES IN THIS PROJECT", side.removeFromTop (16), juce::Justification::centredLeft);
    if (view.places.empty())
    {
        g.setFont (font (12.0f));
        g.drawFittedText ("None yet. Load a patch on Hyperspace's panel, then add it here. "
                          "The Patch parameter switches between them.",
                          side.withTrimmedTop (8).removeFromTop (100), juce::Justification::topLeft, 6);
    }
    foot.reduce (14, 0);
    g.setFont (font (12.0f));
    juce::String said = view.words;
    if (said.isEmpty())
        said = view.link == View::Link::connecting ? "Connecting to Hyperspace"
                                                   : "Drag a slot, or automate it from the DAW. Right-click for more. "
                                                     "A slot moves its param in a patch only once the DAW has moved it there.";
    else
        g.setColour (colour::ring);
    g.drawText (said, foot, juce::Justification::centredLeft, true);
}

void Editor::resized()
{
    auto area = getLocalBounds();
    auto head = area.removeFromTop (kHead);
    takeOver.setBounds (head.removeFromRight (124).reduced (10, 11));
    area.removeFromBottom (kFoot);
    auto side = area.removeFromLeft (kSide).reduced (8, 8);
    side.removeFromTop (20);
    add.setBounds (side.removeFromBottom (28));
    side.removeFromBottom (6);
    setList.setBounds (side);
    area.reduce (6, 6);
    const int rows = kSlots / kColumns;
    for (int i = 0; i < kSlots; ++i)
    {
        const int c = i % kColumns, r = i / kColumns;
        const int x0 = area.getX() + area.getWidth() * c / kColumns, x1 = area.getX() + area.getWidth() * (c + 1) / kColumns;
        const int y0 = area.getY() + area.getHeight() * r / rows, y1 = area.getY() + area.getHeight() * (r + 1) / rows;
        cells[(size_t) i]->setBounds (x0, y0, x1 - x0, y1 - y0);
    }
    picker.setBounds (getLocalBounds());
}
} // namespace hs
