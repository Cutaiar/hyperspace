// Hyperspace Probe: an audio effect that passes its audio through and whose
// editor logs every key, modifier, focus and mouse event it gets, to its own
// window and to ~/Library/Logs/HyperspaceProbe.log, to learn what a host lets
// a plugin window receive.

#include <juce_audio_utils/juce_audio_utils.h>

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
                          private juce::KeyListener
{
public:
    explicit ProbeEditor (ProbeProcessor& p) : AudioProcessorEditor (p)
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
        slider.onDragStart = [&p] { p.slot->beginChangeGesture(); };
        slider.onValueChange = [this, &p] { p.slot->setValueNotifyingHost ((float) slider.getValue()); };
        slider.onDragEnd = [&p] { p.slot->endChangeGesture(); };
        addAndMakeVisible (slider);

        view.setMultiLine (true);
        view.setReadOnly (true);
        view.setFont (juce::FontOptions (juce::Font::getDefaultMonospacedFontName(), 13.0f, juce::Font::plain));
        addAndMakeVisible (view);

        setWantsKeyboardFocus (true);
        addKeyListener (this);
        field.addKeyListener (this);
        setResizable (true, true);
        setResizeLimits (400, 300, 2400, 1600);
        setSize (760, 520);
    }

    ~ProbeEditor() override { log ("editor closed"); }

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
        log ("size " + juce::String (getWidth()) + "x" + juce::String (getHeight())
             + " scale " + juce::String (juce::Component::getApproximateScaleFactorForComponent (this)));
    }

    void mouseDown (const juce::MouseEvent& e) override
    {
        log ("mouse down " + juce::String (e.mods.isPopupMenu() ? "right" : "left")
             + " at " + e.position.toString() + " mods " + describe (e.mods));
        grabKeyboardFocus();
    }

    void mouseWheelMove (const juce::MouseEvent&, const juce::MouseWheelDetails& w) override
    {
        log ("wheel " + juce::String (w.deltaX) + ", " + juce::String (w.deltaY)
             + (w.isSmooth ? " smooth" : ""));
    }

    void modifierKeysChanged (const juce::ModifierKeys& m) override { log ("modifiers " + describe (m)); }
    void focusGained (FocusChangeType) override { log ("focus gained"); }
    void focusLost (FocusChangeType) override { log ("focus lost"); }

private:
    bool keyPressed (const juce::KeyPress& k, juce::Component* from) override
    {
        log ("key " + k.getTextDescription() + "  code " + juce::String (k.getKeyCode())
             + "  char " + juce::String::toHexString ((int) k.getTextCharacter())
             + "  on " + (from == &field ? juce::String ("field") : juce::String ("editor")));
        return false;
    }

    bool keyStateChanged (bool down, juce::Component*) override
    {
        log (juce::String ("key state ") + (down ? "down" : "up"));
        return false;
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

    juce::String host;
    juce::Label title;
    juce::TextEditor field, view;
    juce::Slider slider { juce::Slider::LinearHorizontal, juce::Slider::TextBoxRight };
};

juce::AudioProcessorEditor* ProbeProcessor::createEditor() { return new ProbeEditor (*this); }

juce::AudioProcessor* JUCE_CALLTYPE createPluginFilter() { return new ProbeProcessor(); }
