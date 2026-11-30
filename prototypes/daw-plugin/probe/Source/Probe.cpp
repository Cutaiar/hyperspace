// Hyperspace Probe: an audio effect that passes its audio through and whose
// editor logs every key, modifier, focus and mouse event it gets, to its own
// window and to ~/Library/Logs/HyperspaceProbe.log, to learn what a host lets
// a plugin window receive.

#include <juce_audio_utils/juce_audio_utils.h>
#include "EventTap.h"

namespace
{
juce::File logFile()
{
    return juce::File::getSpecialLocation (juce::File::userHomeDirectory)
        .getChildFile ("Library/Logs/HyperspaceProbe.log");
}

juce::String describe (const juce::ModifierKeys& m)
{
    juce::StringArray s;
    if (m.isCommandDown()) s.add ("cmd");
    if (m.isCtrlDown())    s.add ("ctrl");
    if (m.isAltDown())     s.add ("alt");
    if (m.isShiftDown())   s.add ("shift");
    return s.isEmpty() ? juce::String ("-") : s.joinIntoString ("+");
}
} // namespace

class ProbeEditor;

class ProbeProcessor final : public juce::AudioProcessor
{
public:
    ProbeProcessor()
        : AudioProcessor (BusesProperties()
                              .withInput ("In", juce::AudioChannelSet::stereo(), true)
                              .withOutput ("Out", juce::AudioChannelSet::stereo(), true))
    {
        addParameter (slot = new juce::AudioParameterFloat ({ "slot1", 1 }, "Slot 1", 0.0f, 1.0f, 0.5f));
    }

    const juce::String getName() const override { return "Hyperspace Probe"; }
    void prepareToPlay (double, int) override {}
    void releaseResources() override {}
    bool isBusesLayoutSupported (const BusesLayout& l) const override
    {
        return l.getMainOutputChannelSet() == l.getMainInputChannelSet();
    }
    void processBlock (juce::AudioBuffer<float>&, juce::MidiBuffer&) override {}

    juce::AudioProcessorEditor* createEditor() override;
    bool hasEditor() const override { return true; }
    bool acceptsMidi() const override { return false; }
    bool producesMidi() const override { return false; }
    double getTailLengthSeconds() const override { return 0.0; }
    int getNumPrograms() override { return 1; }
    int getCurrentProgram() override { return 0; }
    void setCurrentProgram (int) override {}
    const juce::String getProgramName (int) override { return {}; }
    void changeProgramName (int, const juce::String&) override {}
    void getStateInformation (juce::MemoryBlock&) override {}
    void setStateInformation (const void*, int) override {}

    juce::AudioParameterFloat* slot = nullptr;
};

class ProbeEditor final : public juce::AudioProcessorEditor,
                          private juce::KeyListener,
                          private juce::Timer
{
public:
    explicit ProbeEditor (ProbeProcessor& p) : AudioProcessorEditor (p), proc (p)
    {
        host = juce::PluginHostType().getHostDescription();
        log ("editor opened in " + host);

        title.setText ("Hyperspace Probe  ·  " + host + "  ·  click here, then type", juce::dontSendNotification);
        addAndMakeVisible (title);

        field.setTextToShowWhenEmpty ("type here: letters, Space, Tab, arrows, Enter, Esc, Cmd-Z, Cmd-C/V", juce::Colours::grey);
        field.onTextChange = [this] { log ("field now: \"" + field.getText() + "\""); };
        addAndMakeVisible (field);

        slider.setRange (0.0, 1.0);
        slider.setValue (p.slot->get(), juce::dontSendNotification);
        slider.onDragStart = [this, &p] { log ("slot 1 gesture begin"); p.slot->beginChangeGesture(); };
        slider.onValueChange = [this, &p]
        {
            p.slot->setValueNotifyingHost ((float) slider.getValue());
            lastSlot = p.slot->get();
        };
        slider.onDragEnd = [this, &p] { p.slot->endChangeGesture(); log ("slot 1 gesture end at " + juce::String (p.slot->get(), 3)); };
        lastSlot = p.slot->get();
        addAndMakeVisible (slider);

        view.setMultiLine (true);
        view.setReadOnly (true);
        view.setFont (juce::FontOptions (juce::Font::getDefaultMonospacedFontName(), 13.0f, juce::Font::plain));
        addAndMakeVisible (view);

        setWantsKeyboardFocus (true);
        addKeyListener (this);
        field.addKeyListener (this);
        addMouseListener (this, true);
        startTimerHz (10);
        setResizable (true, true);
        setResizeLimits (400, 300, 2400, 1600);
        setSize (760, 520);
    }

    ~ProbeEditor() override
    {
        stopTimer();
        removeEventTap (tap);
        log ("editor closed");
    }

    void timerCallback() override
    {
        // The host's own changes to Slot 1 (automation, a linked controller).
        auto v = proc.slot->get();
        if (std::abs (v - lastSlot) > 1.0e-4f)
        {
            log ("HOST set slot 1 to " + juce::String (v, 3));
            lastSlot = v;
            slider.setValue (v, juce::dontSendNotification);
        }
        // The native view exists once the host has put the editor in its window.
        auto* peer = getPeer();
        void* nsview = peer != nullptr ? peer->getNativeHandle() : nullptr;
        if (tap == nullptr && nsview != nullptr)
        {
            tap = installEventTap (nsview, [this] (const juce::String& s) { log (s); });
            log ("event tap on; window " + describeHostWindow (nsview));
        }
        if (nsview != nullptr)
        {
            // The key-window flag flips on every click; log only a change of window, size or scale.
            auto w = describeHostWindow (nsview);
            auto noKey = w.replace (" key", "");
            if (noKey != lastWindow) log ("window now " + w);
            lastWindow = noKey;
        }
    }

    void paint (juce::Graphics& g) override { g.fillAll (juce::Colour (0xff101014)); }

    void resized() override
    {
        auto r = getLocalBounds().reduced (10);
        title.setBounds (r.removeFromTop (24));
        field.setBounds (r.removeFromTop (28));
        r.removeFromTop (6);
        slider.setBounds (r.removeFromTop (24));
        r.removeFromTop (6);
        view.setBounds (r);
        auto* display = juce::Desktop::getInstance().getDisplays().getDisplayForRect (getScreenBounds());
        log ("size " + juce::String (getWidth()) + "x" + juce::String (getHeight())
             + " display scale " + (display != nullptr ? juce::String (display->scale, 1) : juce::String ("?"))
             + " component scale " + juce::String (juce::Component::getApproximateScaleFactorForComponent (this), 2));
    }

    void mouseDown (const juce::MouseEvent& e) override
    {
        log ("mouse down " + juce::String (e.mods.isPopupMenu() ? "right" : "left")
             + " on " + name (e.eventComponent) + " at " + e.getEventRelativeTo (this).position.toString()
             + " mods " + describe (e.mods) + " clicks " + juce::String (e.getNumberOfClicks()));
        if (e.eventComponent == this) grabKeyboardFocus();
    }

    void mouseUp (const juce::MouseEvent& e) override
    {
        log ("mouse up on " + name (e.eventComponent));
    }

    void mouseWheelMove (const juce::MouseEvent& e, const juce::MouseWheelDetails& w) override
    {
        log ("wheel on " + name (e.eventComponent) + " dx " + juce::String (w.deltaX, 4) + " dy " + juce::String (w.deltaY, 4)
             + (w.isSmooth ? " smooth" : "") + (w.isInertial ? " inertial" : ""));
    }

    void modifierKeysChanged (const juce::ModifierKeys& m) override { log ("modifiers " + describe (m)); }
    void focusGained (FocusChangeType) override { log ("focus gained (editor)"); }
    void focusLost (FocusChangeType) override { log ("focus lost (editor)"); }
    void focusOfChildComponentChanged (FocusChangeType) override
    {
        auto* f = juce::Component::getCurrentlyFocusedComponent();
        log ("focus now on " + (f != nullptr ? name (f) : juce::String ("nothing")));
    }

private:
    bool keyPressed (const juce::KeyPress& k, juce::Component* from) override
    {
        if (from != &field && from != this) return false;
        if (from == this && getCurrentlyFocusedComponent() == &field) return false; // already logged on field
        log ("PLUGIN key " + k.getTextDescription() + "  code " + juce::String (k.getKeyCode())
             + "  char " + juce::String::toHexString ((int) k.getTextCharacter())
             + "  on " + (from == &field ? juce::String ("field") : juce::String ("editor")));
        return false;
    }

    bool keyStateChanged (bool down, juce::Component* from) override
    {
        if (from == this) log (juce::String ("PLUGIN key state ") + (down ? "down" : "up"));
        return false;
    }

    juce::String name (juce::Component* c) const
    {
        if (c == &field) return "field";
        if (c == &slider || (c != nullptr && slider.isParentOf (c))) return "slider";
        if (c == &view || (c != nullptr && view.isParentOf (c))) return "log";
        if (c == &title) return "title";
        if (c == this) return "editor";
        return "other";
    }

    void log (const juce::String& s)
    {
        auto line = juce::Time::getCurrentTime().formatted ("%H:%M:%S") + "  " + s;
        logFile().appendText (line + "\n");
        if (view.isShowing() || line.isNotEmpty())
        {
            view.moveCaretToEnd();
            view.insertTextAtCaret (line + "\n");
        }
    }

    ProbeProcessor& proc;
    void* tap = nullptr;
    float lastSlot = 0.0f;
    juce::String lastWindow;
    juce::String host;
    juce::Label title;
    juce::TextEditor field, view;
    juce::Slider slider { juce::Slider::LinearHorizontal, juce::Slider::TextBoxRight };
};

juce::AudioProcessorEditor* ProbeProcessor::createEditor() { return new ProbeEditor (*this); }

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new ProbeProcessor(); }
