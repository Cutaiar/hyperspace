// The plugin's own processor and window, driven by lines on stdin as a host and
// a person would drive them; each line is answered by one line of JSON.

#include "Editor.h"

#include <iostream>
#include <string>
#include <thread>


static juce::var viewJson (hs::Processor& p)
{
    const auto v = p.link().view();
    auto* o = new juce::DynamicObject();
    const juce::var out (o);
    static const char* links[] = { "waiting", "idle", "connecting", "live" };
    o->setProperty ("link", links[(int) v.link]);
    o->setProperty ("words", v.words);
    o->setProperty ("patch", v.patch);
    o->setProperty ("dirty", v.dirty);
    o->setProperty ("current", v.current);
    o->setProperty ("loading", v.loading);
    o->setProperty ("params", v.catalog == nullptr ? 0 : (int) v.catalog->size());
    juce::Array<juce::var> places, slots;
    for (auto& s : v.places)
        places.add (juce::Array<juce::var> { s.place, s.name });
    for (int i = 0; i < hs::kSlots; ++i)
    {
        auto& s = v.slots[(size_t) i];
        if (s.ids.isEmpty() && ! s.driven)
            continue;
        auto* q = new juce::DynamicObject();
        q->setProperty ("slot", i + 1);
        q->setProperty ("id", s.ids[0]);
        q->setProperty ("driven", s.driven);
        q->setProperty ("present", s.present);
        q->setProperty ("eff", s.eff);
        q->setProperty ("text", s.text);
        q->setProperty ("host", p.slot (i).getValue());
        q->setProperty ("name", p.slot (i).getName (64));
        slots.add (juce::var (q));
    }
    o->setProperty ("places", places);
    o->setProperty ("slots", slots);
    o->setProperty ("patch_param", p.patch().getCurrentValueAsText());
    return out;
}

/** The plugin's window, opened by the first `click`, in a host whose menu for a
    parameter has one item, or none (`hostmenu`: on, empty, off). */
struct Window : juce::AudioProcessorEditorHostContext
{
    struct Menu : juce::HostProvidedContextMenu
    {
        Menu (Window& w, juce::String param) : window (w), name (std::move (param)) {}
        juce::PopupMenu getEquivalentPopupMenu() const override
        {
            juce::PopupMenu m;
            if (window.kind == "on")
                m.addItem (1, "Link to controller");
            return m;
        }
        void showNativeMenu (juce::Point<int>) const override { window.opened.add (name); }
        Window& window;
        juce::String name;
    };

    std::unique_ptr<juce::HostProvidedContextMenu> getContextMenuForParameter (const juce::AudioProcessorParameter* q) const override
    {
        if (kind == "off")
            return {};
        return std::make_unique<Menu> (const_cast<Window&> (*this), q->getName (64));
    }

    static juce::Component* find (juce::Component& in, const juce::String& id)
    {
        if (in.getComponentID() == id)
            return &in;
        for (auto* c : in.getChildren())
            if (auto* got = find (*c, id))
                return got;
        return nullptr;
    }

    /** A click in the part named `id`, `x` and `y` from its top left (from its right and bottom when negative);
        `how`: "right" for the other button, "slip" to move 6 to the right before letting go. */
    void click (hs::Processor& p, const juce::String& id, int x, int y, const juce::String& how)
    {
        if (editor == nullptr)
        {
            editor.reset (p.createEditor());
            editor->setHostContext (this);
            editor->setVisible (true);
        }
        dynamic_cast<hs::Editor&> (*editor).refresh();
        auto* part = find (*editor, id);
        for (auto* c = part; c != nullptr; c = c->getParentComponent())
            if (! c->isVisible())
                return;
        if (part == nullptr)
            return;
        const juce::Point<int> at (x < 0 ? part->getWidth() + x : x, y < 0 ? part->getHeight() + y : y);
        auto* c = part->getComponentAt (at);
        if (c == nullptr)
            return;
        const auto pos = c->getLocalPoint (part, at).toFloat();
        const auto now = juce::Time::getCurrentTime();
        const juce::MouseEvent e (juce::Desktop::getInstance().getMainMouseSource(), pos,
                                  how == "right" ? juce::ModifierKeys::rightButtonModifier : juce::ModifierKeys::leftButtonModifier,
                                  juce::MouseInputSource::defaultPressure, 0, 0, 0, 0, c, c, now, pos, now, 1, false);
        if (auto* b = dynamic_cast<juce::Button*> (c))
        {
            b->onClick(); // a button hears a click only from a mouse that is over it
            return;
        }
        c->mouseDown (e);
        if (how != "slip")
        {
            c->mouseUp (e);
            return;
        }
        const juce::MouseEvent moved (e.source, pos.translated (6.0f, 0.0f), e.mods, juce::MouseInputSource::defaultPressure,
                                      0, 0, 0, 0, c, c, now, pos, now, 1, true);
        c->mouseDrag (moved);
        c->mouseUp (moved);
    }

    /** What each row of the open list of params says. */
    juce::StringArray rows()
    {
        juce::StringArray out;
        auto* list = editor != nullptr ? dynamic_cast<juce::ListBox*> (find (*editor, "params")) : nullptr;
        if (list == nullptr || ! list->getParentComponent()->isVisible())
            return out;
        auto* model = list->getListBoxModel();
        for (int i = 0; i < model->getNumRows(); ++i)
            out.add (model->getNameForRow (i));
        return out;
    }

    void type (const juce::String& words)
    {
        if (auto* box = dynamic_cast<juce::TextEditor*> (find (*editor, "search")))
            box->setText (words);
    }

    /** A click on the open list's row that says `name`, the first after the row that says `under`. */
    bool choose (const juce::String& under, const juce::String& name)
    {
        auto* list = dynamic_cast<juce::ListBox*> (find (*editor, "params"));
        const auto all = rows();
        const int from = juce::jmax (0, all.indexOf (under));
        const int row = name.isEmpty() ? from : all.indexOf (name, false, from);
        if (row < 0)
            return false;
        list->getListBoxModel()->listBoxItemClicked (row, mouse (*list));
        return true;
    }

    static juce::MouseEvent mouse (juce::Component& c)
    {
        const auto now = juce::Time::getCurrentTime();
        return { juce::Desktop::getInstance().getMainMouseSource(), {}, juce::ModifierKeys::leftButtonModifier,
                 juce::MouseInputSource::defaultPressure, 0, 0, 0, 0, &c, &c, now, {}, now, 1, false };
    }

    juce::String kind = "off";
    juce::StringArray opened;
    std::unique_ptr<juce::AudioProcessorEditor> editor;
};
static std::unique_ptr<Window> window;

/** The host's transport, as its last block had it. */
struct Head : juce::AudioPlayHead
{
    juce::Optional<PositionInfo> getPosition() const override { return now; }
    PositionInfo now;
};
static Head head;

static juce::var run (hs::Processor& p, const juce::StringArray& a)
{
    const auto verb = a[0];
    const int slot = a[1].getIntValue() - 1;
    if (verb == "set")
        p.slot (slot).setValueNotifyingHost (a[2].getFloatValue());
    else if (verb == "patch")
        p.patch().setValueNotifyingHost (hs::valueOfPlace (a[1].getIntValue()));
    else if (verb == "choose") // as a click in the plugin's list does
        p.choosePatch (a[1].getIntValue());
    else if (verb == "offline")
        p.setNonRealtime (a[1] == "on");
    else if (verb == "block") // block <bpm> <ppq> <bar ppq> <beats> <value> playing|stopped: one audio block
    {
        head.now.setBpm (a[1].getDoubleValue());
        head.now.setPpqPosition (a[2].getDoubleValue());
        head.now.setPpqPositionOfLastBarStart (a[3].getDoubleValue());
        head.now.setTimeSignature (juce::AudioPlayHead::TimeSignature { a[4].getIntValue(), a[5].getIntValue() });
        head.now.setIsPlaying (a[6] == "playing");
        p.setPlayHead (&head);
        juce::AudioBuffer<float> sound (2, 512);
        juce::MidiBuffer midi;
        sound.clear();
        p.processBlock (sound, midi);
    }
    else if (verb == "map")
        p.link().map (slot, a[2]);
    else if (verb == "unmap")
        p.link().unmap (slot);
    else if (verb == "letgo")
        p.link().letGo (slot);
    else if (verb == "add")
        p.link().addPatch();
    else if (verb == "remove")
        p.link().removePatch (a[1].getIntValue());
    else if (verb == "takeover")
        p.link().takeOver();
    else if (verb == "save")
    {
        juce::MemoryBlock m;
        p.getStateInformation (m);
        return juce::File (a[1]).replaceWithData (m.getData(), m.getSize());
    }
    else if (verb == "open")
    {
        juce::MemoryBlock m;
        juce::File (a[1]).loadFileAsData (m);
        p.setStateInformation (m.getData(), (int) m.getSize());
    }
    else if (verb == "hostmenu")
        window->kind = a[1];
    else if (verb == "click")
        window->click (p, a[1], a[2].getIntValue(), a[3].getIntValue(), a[4]);
    else if (verb == "rows")
        return window->rows();
    else if (verb == "type")
        window->type (a.joinIntoString (" ", 1));
    else if (verb == "choose_row") // <node>[/<param>], a space written _
    {
        const auto said = a[1].replaceCharacter ('_', ' ');
        return window->choose (said.upToFirstOccurrenceOf ("/", false, false), said.fromFirstOccurrenceOf ("/", false, false));
    }
    else if (verb == "menus") // the parameters the host was asked to open its menu for
        return window->opened;
    else if (verb == "shot")
    {
        // the window `click` opened, as it stands, or else a fresh one
        const std::unique_ptr<juce::AudioProcessorEditor> fresh (window->editor == nullptr ? p.createEditor() : nullptr);
        auto* e = fresh != nullptr ? fresh.get() : window->editor.get();
        if (a.size() > 2)
            dynamic_cast<hs::Editor&> (*e).pick (a[2].getIntValue() - 1);
        const auto image = e->createComponentSnapshot (e->getLocalBounds(), true, 2.0f);
        juce::File file (a[1]);
        file.deleteFile();
        juce::FileOutputStream out (file);
        return juce::PNGImageFormat().writeImageToStream (image, out);
    }
    return viewJson (p);
}

int main()
{
    const juce::ScopedJuceInitialiser_GUI gui;
    const std::unique_ptr<juce::AudioProcessor> made (createPluginFilter());
    auto& p = dynamic_cast<hs::Processor&> (*made);
    window = std::make_unique<Window>();
    p.prepareToPlay (48000.0, 512);
    std::thread reader ([&p] {
        std::string line;
        while (std::getline (std::cin, line) && line != "quit")
            juce::MessageManager::callAsync ([&p, line] {
                const auto a = juce::StringArray::fromTokens (juce::String (line), " ", {});
                std::cout << juce::JSON::toString (run (p, a), true) << std::endl;
            });
        juce::MessageManager::getInstance()->stopDispatchLoop();
    });
    juce::MessageManager::getInstance()->runDispatchLoop();
    reader.join();
    window.reset();
    return 0;
}
