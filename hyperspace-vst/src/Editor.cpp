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

static constexpr int kColumns = 8, kHead = 48, kFoot = 26, kSide = 196, kCross = 22, kTakeOut = 62;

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
        tip = s.ids[0] + " is not in this patch\nClick the name to change or clear it";
    else
        tip = s.ids.joinIntoString (", ") + "\nClick the name to change or clear it" + (s.driven ? "\nThe DAW is moving it in this patch" : "\nAt the patch's own value until the DAW moves it");
    setTooltip (tip);
    repaint();
}

float SlotCell::shown() const { return now.driven || now.ids.isEmpty() ? processor.slot (slot).getValue() : now.norm; }

SlotCell::Parts SlotCell::parts() const
{
    Parts p;
    p.frame = getLocalBounds().toFloat().reduced (3.0f);
    p.control = p.frame.reduced (5.0f, 4.0f);
    p.number = p.control.removeFromTop (12.0f);
    if (! now.ids.isEmpty())
    {
        p.value = p.control.removeFromBottom (13.0f);
        p.name = p.control.removeFromBottom (25.0f);
    }
    return p;
}

bool SlotCell::picksAt (juce::Point<int> at) const
{
    return getLocalBounds().contains (at) && (now.ids.isEmpty() || ! parts().control.contains (at.toFloat()));
}

void SlotCell::paint (juce::Graphics& g)
{
    const auto [area, top, inside, name, value] = parts();
    const bool empty = now.ids.isEmpty(), on = live && now.present;
    g.setColour (empty ? colour::ground : colour::raised);
    g.fillRoundedRectangle (area, 5.0f);
    g.setColour (now.driven && ! empty ? colour::accent.withAlpha (0.55f) : colour::line);
    g.drawRoundedRectangle (area.reduced (0.5f), 5.0f, 1.0f);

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

void SlotCell::mouseMove (const juce::MouseEvent& e)
{
    setMouseCursor (live && picksAt (e.getPosition()) ? juce::MouseCursor::PointingHandCursor : juce::MouseCursor::NormalCursor);
}

void SlotCell::mouseDown (const juce::MouseEvent& e)
{
    picking = false;
    if (e.mods.isPopupMenu())
    {
        if (! (hostMenu && hostMenu (processor.slot (slot))) && onPick)
            onPick (slot);
        return;
    }
    picking = picksAt (e.getPosition());
    if (now.kind == "toggle" || now.kind == "trigger")
    {
        if (picking)
            return;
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
    else if (std::exchange (picking, false) && picksAt (e.getPosition()) && onPick)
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
    list.setComponentID ("params");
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
    used = ! v.slots[(size_t) i].ids.isEmpty();
    driven = v.slots[(size_t) i].driven;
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
    acts.clear();
    if (used && search.isEmpty())
    {
        acts.push_back (Act::clear);
        if (driven)
            acts.push_back (Act::letGo);
    }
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
    if (acts.empty())
        list.selectRow (0);
    else
        list.deselectAllRows(); // Return clears nothing that was not chosen
    list.repaint();
}

void Picker::choose (int row)
{
    if (! juce::isPositiveAndBelow (row, getNumRows()))
        return;
    if (const auto n = (int) acts.size(); row >= n)
        processor.link().map (slot, (*catalog)[hits[(size_t) (row - n)]].id);
    else if (acts[(size_t) row] == Act::clear)
        processor.link().unmap (slot);
    else
        processor.link().letGo (slot);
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
    if (! juce::isPositiveAndBelow (row, getNumRows()))
        return;
    if (selected)
        g.fillAll (colour::line);
    auto area = juce::Rectangle<int> (w, h).reduced (8, 0);
    const int n = (int) acts.size();
    if (row < n)
    {
        g.setColour (colour::accent);
        g.setFont (font (13.0f));
        g.drawText (acts[(size_t) row] == Act::clear ? "Nothing (clear this slot)" : "Use the patch's own value",
                    area, juce::Justification::centredLeft, true);
        if (row == n - 1)
        {
            g.setColour (colour::dim);
            g.drawHorizontalLine (h - 1, 0.0f, (float) w);
        }
        return;
    }
    auto& p = (*catalog)[hits[(size_t) (row - n)]];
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
    list.setComponentID ("patches");
    list.addMouseListener (this, true);
    addAndMakeVisible (list);
}

void SetList::hover (int place)
{
    if (hovered == place)
        return;
    hovered = place;
    asked = -1;
    list.repaint();
}

void SetList::mouseMove (const juce::MouseEvent& e)
{
    const auto at = e.getEventRelativeTo (&list).getPosition();
    const int row = list.getRowContainingPosition (at.x, at.y);
    hover (juce::isPositiveAndBelow (row, (int) places.size()) ? places[(size_t) row].place : -1);
}

void SetList::mouseExit (const juce::MouseEvent&)
{
    if (! list.isMouseOver (true))
        hover (-1);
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
    if (p.place == asked)
    {
        g.setColour (colour::bad);
        g.drawText ("Take out", area.removeFromRight (kTakeOut - 10), juce::Justification::centredRight);
    }
    else if (p.place == hovered)
    {
        const auto cross = area.removeFromRight (kCross - 10).toFloat().withSizeKeepingCentre (8.0f, 8.0f);
        g.setColour (colour::dim);
        g.drawLine ({ cross.getTopLeft(), cross.getBottomRight() }, 1.5f);
        g.drawLine ({ cross.getBottomLeft(), cross.getTopRight() }, 1.5f);
    }
    g.setColour (here ? colour::accent : colour::words);
    g.drawText (p.name.fromLastOccurrenceOf ("/", false, false), area, juce::Justification::centredLeft, true);
}

void SetList::listBoxItemClicked (int row, const juce::MouseEvent& e)
{
    if (! juce::isPositiveAndBelow (row, (int) places.size()))
        return;
    if (e.mods.isPopupMenu())
    {
        backgroundClicked (e);
        return;
    }
    const int place = places[(size_t) row].place, right = list.getVisibleRowWidth() - e.x;
    if (place == asked && right < kTakeOut)
    {
        asked = -1;
        processor.link().removePatch (place);
    }
    else if (place != asked && right < kCross)
    {
        hovered = asked = place;
        list.repaint();
    }
    else
        processor.choosePatch (place);
}

void SetList::backgroundClicked (const juce::MouseEvent& e)
{
    if (e.mods.isPopupMenu() && hostMenu)
        hostMenu (processor.patch());
}

// ---- the window ----

Editor::Editor (Processor& p) : AudioProcessorEditor (p), processor (p), setList (p), picker (p)
{
    setLookAndFeel (nullptr);
    const HostMenu menu = [this] (const juce::AudioProcessorParameter& param) { return openHostMenu (param); };
    setList.hostMenu = menu;
    addAndMakeVisible (setList);
    for (int i = 0; i < kSlots; ++i)
    {
        cells.push_back (std::make_unique<SlotCell> (p, i));
        cells.back()->onPick = [this] (int slot) { pick (slot); };
        cells.back()->hostMenu = menu;
        cells.back()->setComponentID ("slot" + juce::String (i + 1));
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

bool Editor::openHostMenu (const juce::AudioProcessorParameter& param)
{
    auto* host = getHostContext();
    if (host == nullptr)
        return false;
    const std::shared_ptr<juce::HostProvidedContextMenu> menu = host->getContextMenuForParameter (&param);
    if (menu == nullptr || menu->getEquivalentPopupMenu().getNumItems() == 0)
        return false;
    hostsMenu = menu;
    menu->showNativeMenu (getMouseXYRelative()); // last: the host may close this window before it returns
    return true;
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
                                                   : "Drag a slot, click its name to change it, or right-click it for the DAW's menu. "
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
