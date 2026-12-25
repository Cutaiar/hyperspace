#pragma once

#include "PatchSet.h"

#include <juce_events/juce_events.h>

#include <atomic>
#include <deque>
#include <functional>
#include <map>
#include <memory>
#include <mutex>
#include <vector>

namespace hs
{
/** What the host has said, written from whatever thread the host uses (the
    audio thread among them) and read by the link's: `live` in real time, which
    is what the engine hears and the project saves, `moves` counting its
    changes; `rendered` in an offline render, which only the host reads back. */
struct HostValue
{
    std::atomic<float> live { 0.0f }, rendered { 0.0f };
    std::atomic<uint32_t> moves { 0 };

    /** Take `v`; a value that is no change is no move, nor is one of an offline render. */
    void hostSet (float v, bool offline)
    {
        rendered.store (v);
        if (! offline && ! juce::approximatelyEqual (live.exchange (v), v))
            moves.fetch_add (1);
    }

    /** `v` stands, by no move of the host's. */
    void rest (float v)
    {
        live.store (v);
        rendered.store (v);
    }
};

/** The DAW's playhead at the last audio block, in quarter notes; `at` is this
    machine's monotonic clock in seconds then, 0 before any. */
struct Transport
{
    double bpm = 0, ppq = 0, bar = 0, at = 0;
    int num = 4, den = 4;
    bool playing = false;
};

struct HostValues
{
    juce::SpinLock transportLock; // the audio thread only tries it
    Transport transport;
    std::atomic<bool> followTempo { true }; // Hyperspace takes the DAW's tempo
    std::array<HostValue, kSlots> slots;
    HostValue patch; // 0: none; (place + 1) / kPatches
    std::atomic<bool> offline { false }; // the host renders faster or slower than real time
};

inline int placeOfValue (float v) { return juce::roundToInt (v * (float) kPatches) - 1; }
inline float valueOfPlace (int place) { return (float) (place + 1) / (float) kPatches; }

/** A param a slot may be mapped to, as the engine describes it. */
struct ParamInfo
{
    juce::String id, label, group, node, kind, tip;
    juce::StringArray choices;
};
using Catalog = std::vector<ParamInfo>;

/** What the window draws, copied out whole. */
struct View
{
    enum class Link { waiting, idle, connecting, live };

    struct Slot
    {
        juce::StringArray ids;
        juce::String label, group, kind, text;
        juce::StringArray choices;
        float norm = 0, eff = 0;
        bool present = false; // the loaded patch has the param
        bool driven = false;  // the host is moving it in this patch
        bool modulated = false;
    };

    struct Place
    {
        int place = 0;
        juce::String name;
    };

    Link link = Link::waiting;
    juce::String words;      // the link, or the last thing refused
    juce::String patch;      // the loaded patch's name
    bool dirty = false;
    int current = -1;        // its place in the set; -1: not in it
    int loading = -1;
    bool sameNameInSet = false;
    std::vector<Place> places;
    std::array<Slot, kSlots> slots;
    std::shared_ptr<const Catalog> catalog;
    std::map<juce::String, juce::String> owners; // param id → what else performs it, in words
};

/** The plugin's session with a running Hyperspace, on a thread of its own:
    hyperspace.control/1 over ZeroMQ, in the ``plugin`` role.

    It feeds the slots the host moves as lanes, keeps the project's patch set up
    to date with what is edited on the panel, loads a patch of the set when the
    host's Patch parameter moves, and maps slots by making routes in the loaded
    patch. Nothing here is called on the audio thread, which only writes
    `HostValues`.

    One plugin drives an engine at a time. In one process the first to connect
    holds it and the rest wait; between processes the engine refuses a hello that
    waits while another has the session, and `takeOver` says one that does not.
    A plugin that waited loads its project's patch when its turn comes. */
class EngineLink : private juce::Thread
{
public:
    /** Told on the link's thread. */
    struct Listener
    {
        virtual ~Listener() = default;
        /** The slots' names or the set's changed: the host's names for its parameters did. */
        virtual void namesChanged() = 0;
        /** What the project saves changed. */
        virtual void stateChanged() = 0;
        /** Slot `slot` was mapped to a param that stands at `norm`. */
        virtual void slotMapped (int slot, float norm) = 0;
        /** The loaded patch was put in the set at `place`. */
        virtual void patchPlaced (int place) = 0;
    };

    EngineLink (HostValues&, Listener&);
    ~EngineLink() override;

    void start();

    // ---- from the window (any thread but the audio thread) ----
    void map (int slot, const juce::String& id);
    void unmap (int slot);
    /** The patch's own value stands until the host moves the slot again. */
    void letGo (int slot);
    /** A person moved the slot in the window: it is the host's to move from
        then on, though the value be the one the host had already. */
    void tookHold (int slot);
    /** The loaded patch into the set, or over the patch of its name there. */
    void addPatch();
    void removePatch (int place);
    void loadPatch (int place);
    void takeOver();

    View view() const;
    uint32_t viewSerial() const { return serial.load(); }

    // ---- the project ----
    PatchSet patchSet() const;
    /** The set of a project just opened: its last patch is loaded. */
    void openProject (PatchSet);

    /** The folder the engine writes `control.json` in. */
    static juce::File folder();

private:
    struct Sockets;
    using Reply = std::function<void (const juce::var& answer, const juce::String& refusal, const juce::String& code)>;

    void run() override;
    void receive (std::vector<juce::var>& answers, std::vector<juce::var>& events, juce::var& feed);
    void tick();
    void changed() { serial.fetch_add (1); }
    void post (std::function<void()>);

    // the session
    void connect (double now);
    void disconnect (View::Link, const juce::String& words, double retryIn);
    void welcomed (const juce::var&);
    void lost();
    void ask (const juce::String& op, std::initializer_list<std::pair<const char*, juce::var>> fields, Reply);
    /** `lanes`, where given, are the slots' as they stand when the commands land. */
    void batch (const juce::String& label, juce::Array<juce::var> commands, Reply, const juce::var& lanes = {});
    void onEvent (const juce::var&);
    void onSnapshot (const juce::var&);
    void onDescribe (const juce::var&);
    void subscribeSlots();

    // the set
    void takeHostMoves();
    void requestLoad (int place);
    void pumpLoad();
    void askPatchText (std::function<void()> then = {});
    void onPatchText (const juce::String& name, const juce::String& text, int placeAsked, int load);
    void place();
    void detach();
    uint32_t& drivenNow();
    int targetPlace() const;

    void feedLanes (double now);
    juce::var transportNow (double now);
    juce::var lanesNow (uint32_t mask, double now);
    const ParamInfo* info (const juce::String& id) const;
    static double seconds() { return juce::Time::getMillisecondCounterHiRes() * 0.001; }

    HostValues& host;
    Listener& listener;
    std::unique_ptr<Sockets> io;
    std::atomic<uint32_t> serial { 1 };

    // everything below is held by `lock`; the sockets are the link thread's alone
    mutable std::mutex lock;
    std::deque<std::function<void()>> posted;
    std::deque<std::function<void()>> told; // the listener's news, said with the lock let go

    View::Link link = View::Link::waiting;
    juce::String words, token;
    juce::String client; // what the engine calls this session
    double retryAt = 0, pingAt = 0;
    bool ready = false;
    bool taking = false;  // the person asked for the session, whoever has it
    bool restore = false; // another plugin had the engine: what it left loaded is not this project's

    int asked = 0;
    struct Waiting { Reply reply; double deadline; };
    std::map<int, Waiting> waiting;

    juce::String deck, runId, lastRun;
    juce::int64 seq = -1;
    bool snapDue = false, descDue = false, textDue = false;
    bool snapAsked = false, descAsked = false, textAsked = false;
    double snapAt = -1e9, descAt = -1e9, textAt = -1e9;

    juce::String patchName, liveText;
    int liveLoad = 0; // the engine's number for the load `liveText` came from
    int loadAt = 0;   // … and for the one the project's copy is of: another number is another load
    bool dirty = false;
    SlotMap slots;
    std::shared_ptr<const Catalog> catalog;
    std::map<juce::String, size_t> catalogAt;
    std::map<juce::String, juce::String> owners;
    std::map<juce::String, float> norms;
    juce::StringArray subscribed;
    struct Reading { float norm = 0, eff = 0; bool modulated = false; juce::String text; };
    std::map<juce::String, Reading> readings;

    PatchSet set;
    int current = -1, loading = -1, want = -1;
    bool projectOpened = false, placing = false;
    uint32_t looseDriven = 0;

    std::array<uint32_t, kSlots> slotMoves {};
    uint32_t patchMoves = 0;
    uint32_t fed = 0; // the lanes this session has made
    std::array<float, kSlots> slotSaid {}; // each slot as the host last had it in real time
    std::array<float, kSlots> fedValue {};
    uint32_t fedMask = 0;
    double fedAt = -1e9;
    double toldAt = 0; // the `at` of the last transport sent
};
} // namespace hs
