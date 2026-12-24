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
    else if (verb == "map")
        p.link().map (slot, a[2]);
    else if (verb == "unmap")
        p.link().unmap (slot);
    else if (verb == "drive")
        p.link().setDriven (slot, a[2] == "on");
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
    else if (verb == "shot")
    {
        const std::unique_ptr<juce::AudioProcessorEditor> e (p.createEditor());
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
    return 0;
}
