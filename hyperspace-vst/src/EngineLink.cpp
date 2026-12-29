#include "EngineLink.h"

#include <zmq.h>

#include <csignal>

namespace hs
{
static constexpr const char* kProtocol = "hyperspace.control/1";
static constexpr double kRetryS = 1.0;
static constexpr double kAnswerS = 6.0;   // an engine silent this long is gone
static constexpr double kPingS = 1.0;
static constexpr double kSnapshotS = 0.3; // the engine refuses a client's snapshots any closer
static constexpr double kTextS = 1.0;     // how often an edited patch's text is read back
static constexpr double kFedAgainS = 0.25; // a lane unfed for a second is marked stale on the panel
static constexpr double kTransportS = 0.015; // the engine reads the transport once a frame
static constexpr double kBlockGoneS = 0.5;
static constexpr double kHeldS = 2.0;     // how often a plugin that waits its turn asks again
static constexpr int kPollMs = 4;

static std::atomic<EngineLink*> holder { nullptr }; // the link that drives, of this process's

static const juce::String kWaitingWords = "Hyperspace is not running";
static const juce::String kIdleHere = "Another Hyperspace plugin in this project is connected";
static const juce::String kIdleElsewhere = "Another project's Hyperspace plugin is connected";

static juce::var object (std::initializer_list<std::pair<const char*, juce::var>> fields)
{
    auto* o = new juce::DynamicObject();
    for (auto& [k, v] : fields)
        o->setProperty (k, v);
    return juce::var (o);
}

// ---- the sockets ----

struct EngineLink::Sockets
{
    void* ctx = zmq_ctx_new();
    void* requests = nullptr;
    void* events = nullptr;
    void* feed = nullptr;
    void* lanes = nullptr;
    std::string topic, key;

    ~Sockets()
    {
        for (auto* s : { requests, events, feed, lanes })
            if (s != nullptr)
                zmq_close (s);
        zmq_ctx_term (ctx);
    }

    void* open (int type, const juce::String& endpoint, bool conflate = false)
    {
        auto* s = zmq_socket (ctx, type);
        if (s == nullptr)
            return nullptr;
        const int zero = 0, one = 1;
        zmq_setsockopt (s, ZMQ_LINGER, &zero, sizeof (zero));
        if (conflate)
            zmq_setsockopt (s, ZMQ_CONFLATE, &one, sizeof (one));
        if (zmq_connect (s, endpoint.toRawUTF8()) != 0)
        {
            zmq_close (s);
            return nullptr;
        }
        return s;
    }

    static bool send (void* s, const std::string& data)
    {
        return s != nullptr && zmq_send (s, data.data(), data.size(), ZMQ_DONTWAIT) >= 0;
    }

    static bool receive (void* s, std::string& out)
    {
        if (s == nullptr)
            return false;
        zmq_msg_t m;
        zmq_msg_init (&m);
        const bool got = zmq_msg_recv (&m, s, ZMQ_DONTWAIT) >= 0;
        if (got)
            out.assign (static_cast<const char*> (zmq_msg_data (&m)), zmq_msg_size (&m));
        zmq_msg_close (&m);
        return got;
    }
};

static std::string text (const juce::var& v) { return juce::JSON::toString (v, true).toStdString(); }
static juce::var parsed (const std::string& s, size_t from = 0)
{
    return juce::JSON::parse (juce::String::fromUTF8 (s.data() + from, (int) (s.size() - from)));
}

juce::File EngineLink::folder()
{
    const auto said = juce::SystemStats::getEnvironmentVariable ("HYPERSPACE_CONTROL", {});
    return said.isNotEmpty() ? juce::File (said)
                             : juce::File::getSpecialLocation (juce::File::userHomeDirectory)
                                   .getChildFile (".hyperspace/control");
}

// ---- the thread ----

EngineLink::EngineLink (HostValues& h, Listener& l) : juce::Thread ("Hyperspace link"), host (h), listener (l) {}

EngineLink::~EngineLink()
{
    stopThread (4000);
    auto* me = this;
    holder.compare_exchange_strong (me, nullptr);
}

void EngineLink::start()
{
    if (! isThreadRunning())
        startThread();
}

void EngineLink::run()
{
    while (! threadShouldExit())
    {
        std::vector<juce::var> answers, events;
        juce::var feed;
        receive (answers, events, feed); // waits, and parses, with the lock let go

        std::deque<std::function<void()>> news;
        {
            const std::scoped_lock held (lock);
            for (auto& a : answers)
            {
                const auto it = waiting.find ((int) a.getProperty ("ask", -1));
                if (it == waiting.end())
                    continue;
                auto reply = std::move (it->second.reply);
                waiting.erase (it);
                const auto refusal = a["op"].toString() == "refusal" ? a["refusal"] : juce::var();
                reply (a, refusal["words"].toString(), refusal["code"].toString());
                if (io == nullptr)
                    break;
            }
            if (io != nullptr)
                for (auto& e : events)
                    onEvent (e);
            if (auto* ids = feed["ids"].getDynamicObject())
            {
                for (auto& [id, v] : ids->getProperties())
                    readings[id.toString()] = { (float) v.getProperty ("norm", 0.0f), (float) v.getProperty ("eff", 0.0f),
                                                (bool) v["modulated"], v.getProperty ("eff_text", v["text"]).toString() }; // the param as it stands: its own readout with nothing riding it
                changed();
            }
            while (! posted.empty())
            {
                auto fn = std::move (posted.front());
                posted.pop_front();
                fn();
            }
            tick();
            news.swap (told);
        }
        for (auto& say : news)
            say();
    }

    const std::scoped_lock held (lock);
    if (io != nullptr && ready)
    {
        ask ("bye", {}, [] (auto&&...) {});
        zmq_pollitem_t item { io->requests, 0, ZMQ_POLLIN, 0 };
        zmq_poll (&item, 1, 200); // the answer says the goodbye was read
    }
    waiting.clear();
    io.reset();
}

void EngineLink::receive (std::vector<juce::var>& answers, std::vector<juce::var>& events, juce::var& feed)
{
    if (io == nullptr)
    {
        wait (30);
        return;
    }
    std::vector<zmq_pollitem_t> items;
    for (auto* s : { io->requests, io->events, io->feed })
        if (s != nullptr)
            items.push_back ({ s, 0, ZMQ_POLLIN, 0 });
    zmq_poll (items.data(), (int) items.size(), kPollMs);

    std::string data;
    while (Sockets::receive (io->requests, data))
        if (auto v = parsed (data); v["op"].toString() != "here")
            answers.push_back (v);
    while (Sockets::receive (io->events, data))
        if (data.size() > 1)
            events.push_back (parsed (data, 1)); // after the topic, "E"
    if (Sockets::receive (io->feed, data) && data.size() > io->topic.size())
        feed = parsed (data, io->topic.size());
}

void EngineLink::post (std::function<void()> fn)
{
    const std::scoped_lock held (lock);
    posted.push_back (std::move (fn));
}

void EngineLink::tick()
{
    const double now = seconds();
    takeHostMoves();

    if (holder.load() != this)
    {
        EngineLink* none = nullptr;
        if (! holder.compare_exchange_strong (none, this))
        {
            if (link != View::Link::idle || io != nullptr)
                disconnect (View::Link::idle, kIdleHere, 0);
            restore = true;
            return;
        }
        retryAt = 0;
    }

    if (io == nullptr)
    {
        if (now >= retryAt)
            connect (now);
        return;
    }
    for (auto& [n, w] : waiting)
        if (now > w.deadline)
        {
            disconnect (View::Link::waiting, "Hyperspace stopped answering", kRetryS);
            return;
        }
    if (! ready)
        return;

    if (now - pingAt >= kPingS)
    {
        pingAt = now;
        ask ("ping", {}, [this] (const juce::var&, const juce::String&, const juce::String& code) {
            if (code == "no-client")
                lost();
        });
    }
    pumpLoad();
    if (loading < 0)
    {
        if (snapDue && ! snapAsked && now - snapAt >= kSnapshotS)
        {
            snapDue = false;
            snapAsked = true;
            snapAt = now;
            ask ("snapshot", {}, [this] (const juce::var& a, const juce::String& refusal, const juce::String&) {
                snapAsked = false;
                if (refusal.isNotEmpty())
                    snapDue = true;
                else
                    onSnapshot (a["snapshot"]);
            });
        }
        if (descDue && ! descAsked && now - descAt >= kSnapshotS)
        {
            descDue = false;
            descAsked = true;
            descAt = now;
            ask ("describe", {}, [this] (const juce::var& a, const juce::String& refusal, const juce::String&) {
                descAsked = false;
                if (refusal.isNotEmpty())
                    descDue = true; // asked too soon after the last: again shortly
                else
                    onDescribe (a["describe"]);
            });
        }
        if (textDue && ! textAsked && ! placing && now - textAt >= kTextS)
            askPatchText();
    }
    if (deck.isNotEmpty()) // until then what is loaded may be another project's
        feedLanes (now);
}

// ---- the session ----

void EngineLink::connect (double now)
{
    retryAt = now + kRetryS;
    const auto found = juce::JSON::parse (folder().getChildFile ("control.json"));
    const int pid = found.getProperty ("pid", 0);
    if (! found.isObject() || pid <= 0 || (kill (pid, 0) != 0 && errno == ESRCH))
    {
        if (link != View::Link::waiting || words != kWaitingWords)
        {
            link = View::Link::waiting;
            words = kWaitingWords;
            changed();
        }
        return;
    }
    token = found["token"].toString();

    io = std::make_unique<Sockets>();
    io->requests = io->open (ZMQ_DEALER, found["cmd"].toString());
    if (io->requests == nullptr)
    {
        disconnect (View::Link::waiting, "Hyperspace's control socket would not open", kRetryS);
        return;
    }
    if (link != View::Link::idle)
    {
        link = View::Link::connecting;
        changed();
    }
    ask ("hello",
         { { "proto", kProtocol }, { "token", token }, { "name", kClientName }, { "role", "plugin" },
           { "instance", kInstance }, { "wait", ! taking }, { "refuse_questions", true } },
         [this] (const juce::var& a, const juce::String& refusal, const juce::String& code) {
             if (code == "held")
             {
                 restore = true;
                 disconnect (View::Link::idle, kIdleElsewhere, kHeldS);
             }
             else if (refusal.isNotEmpty())
                 disconnect (View::Link::waiting, refusal, kRetryS);
             else
                 welcomed (a);
         });
}

void EngineLink::disconnect (View::Link as, const juce::String& why, double retryIn)
{
    waiting.clear();
    io.reset();
    ready = snapAsked = descAsked = textAsked = placing = false;
    loading = want = -1;
    fed = fedMask = 0;
    seq = -1;
    subscribed.clear();
    readings.clear();
    link = as;
    words = why;
    retryAt = seconds() + retryIn;
    changed();
}

void EngineLink::welcomed (const juce::var& w)
{
    bool routes = false;
    if (auto* verbs = w["verbs"].getArray())
        routes = verbs->contains (juce::var ("route"));
    if (! routes || ! w.hasProperty ("ingest"))
    {
        disconnect (View::Link::waiting, "This Hyperspace is older than the plugin: update it", 5.0);
        return;
    }
    client = w["client"].toString();
    io->topic = w["topic"].toString().toStdString();
    io->key = w["ingest_key"].toString().toStdString();
    io->events = io->open (ZMQ_SUB, w["events"].toString());
    io->feed = io->open (ZMQ_SUB, w["feed"].toString(), true);
    io->lanes = io->open (ZMQ_PUSH, w["ingest"].toString(), true);
    if (io->events == nullptr || io->feed == nullptr || io->lanes == nullptr)
    {
        disconnect (View::Link::waiting, "Hyperspace's control sockets would not open", kRetryS);
        return;
    }
    zmq_setsockopt (io->events, ZMQ_SUBSCRIBE, "E", 1);
    zmq_setsockopt (io->feed, ZMQ_SUBSCRIBE, io->topic.data(), io->topic.size());
    pingAt = seconds();
    ready = true;
    taking = false;
    words.clear();
    snapDue = descDue = true;
    textDue = false;
    snapAt = descAt = textAt = -1e9;
    deck.clear();
    changed();
}

void EngineLink::lost()
{
    // The engine ends a session another plugin took over, and one whose
    // connection dropped (a Mac that slept). The next hello tells them apart:
    // it waits, so it is refused while another has the session.
    disconnect (View::Link::waiting, {}, 0);
}

void EngineLink::ask (const juce::String& op, std::initializer_list<std::pair<const char*, juce::var>> fields, Reply reply)
{
    auto msg = object (fields);
    msg.getDynamicObject()->setProperty ("op", op);
    msg.getDynamicObject()->setProperty ("ask", ++asked);
    waiting[asked] = { std::move (reply), seconds() + kAnswerS };
    Sockets::send (io->requests, text (msg));
}

void EngineLink::batch (const juce::String& label, juce::Array<juce::var> commands, Reply reply, const juce::var& lanes)
{
    const auto whole = object ({ { "client", client }, { "label", label }, { "commands", commands } });
    auto answered = [reply = std::move (reply)] (const juce::var& a, const juce::String& refusal, const juce::String& code) {
             const auto r = a["reply"];
             if (refusal.isNotEmpty() || (bool) r["ok"])
                 reply (r, refusal, code);
             else
                 reply (r, r["refusal"]["words"].toString(), r["refusal"]["code"].toString());
         };
    if (lanes.isObject())
        ask ("batch", { { "batch", whole }, { "lanes", lanes } }, std::move (answered));
    else
        ask ("batch", { { "batch", whole } }, std::move (answered));
}

void EngineLink::onEvent (const juce::var& e)
{
    const auto n = (juce::int64) e.getProperty ("seq", -1);
    const bool missed = seq < 0 || e["run"].toString() != runId || n > seq + 1;
    if (! missed && n <= seq)
        return;
    seq = n;
    runId = e["run"].toString();
    if (missed)
    {
        snapDue = descDue = textDue = true;
        return;
    }
    if (e.hasProperty ("deck") && deck.isNotEmpty() && e["deck"].toString() != deck)
        return;
    const auto kind = e["kind"].toString();
    if (kind == "edited")
    {
        dirty = e["dirty"];
        textDue = true;
        changed();
    }
    else if (kind == "patch")
        snapDue = descDue = textDue = true;
    else if (kind == "table")
        snapDue = textDue = true;
    else if (kind == "graph" || kind == "params")
        snapDue = descDue = true;
    else if (kind == "gap")
        snapDue = descDue = textDue = true;
}

void EngineLink::onSnapshot (const juce::var& s)
{
    const bool first = deck.isEmpty();
    const auto loaded = s["loaded"];
    const auto nameWas = patchName;
    const int mappedWas = countMapped (slots);

    deck = s["deck"].toString();
    runId = s["run"].toString();
    seq = juce::jmax (seq, (juce::int64) s.getProperty ("seq", 0));
    patchName = loaded["name"].toString();
    dirty = loaded["dirty"];
    slots = slotsOfRoutes (s["routes"]);

    owners.clear();
    norms.clear();
    const auto* columns = s["values"]["columns"].getArray();
    const auto* rows = s["values"]["rows"].getArray();
    if (columns != nullptr && rows != nullptr)
    {
        const int id = columns->indexOf ("id"), norm = columns->indexOf ("norm"), owner = columns->indexOf ("owner"),
                  said = columns->indexOf ("owner_words");
        for (auto& row : *rows)
        {
            const auto pid = row[id].toString();
            norms[pid] = (float) row[norm];
            if (! row[owner].isVoid() && slotOfLane (row[owner].toString()) < 0)
                owners[pid] = row[said].toString();
        }
    }
    changed();
    told.push_back ([this] { listener.namesChanged(); });

    if (first)
    {
        link = View::Link::live;
        const bool other = runId != lastRun;
        lastRun = runId;
        const bool ours = ! (projectOpened || other || restore);
        projectOpened = restore = false;
        if (! ours)
            current = -1;
        if (! ours && set.has (set.last))
            requestLoad (set.last);
        else
            textDue = true;
    }
    else if (current < 0 && ! placing && loading < 0 && patchName == nameWas && countMapped (slots) > mappedWas)
        place(); // a slot learned on the panel: the patch it is in belongs to the project
    subscribeSlots();
}

void EngineLink::onDescribe (const juce::var& d)
{
    auto got = std::make_shared<Catalog>();
    catalogAt.clear();
    if (auto* params = d["params"].getArray())
        for (auto& p : *params)
        {
            // what a route may drive: the engine refuses the rest in words
            if (! (bool) p["modulatable"] || (bool) p["alias"] || p["part"].toString() != "patch")
                continue;
            ParamInfo i { p["id"].toString(), p["label"].toString(), p["group"].toString(), p["node"].toString(),
                          p["kind"].toString(), p["tip"].toString(), {} };
            if (auto* choices = p["choices"].getArray())
                for (auto& c : *choices)
                    i.choices.add (c.toString());
            catalogAt[i.id] = got->size();
            got->push_back (std::move (i));
        }
    catalog = std::move (got);
    changed();
    told.push_back ([this] { listener.namesChanged(); });
}

void EngineLink::subscribeSlots()
{
    juce::StringArray ids;
    for (auto& s : slots)
        for (auto& id : s)
            if (norms.count (id) != 0)
                ids.addIfNotAlreadyThere (id);
    if (ids == subscribed)
        return;
    subscribed = ids;
    readings.clear();
    juce::Array<juce::var> list;
    for (auto& id : ids)
        list.add (id);
    ask ("subscribe", { { "ids", list } }, [this] (const juce::var&, const juce::String& refusal, const juce::String&) {
        if (refusal.isNotEmpty())
            subscribed.clear();
    });
}

const ParamInfo* EngineLink::info (const juce::String& id) const
{
    const auto it = catalogAt.find (id);
    return catalog != nullptr && it != catalogAt.end() ? &(*catalog)[it->second] : nullptr;
}

// ---- the slots ----

int EngineLink::targetPlace() const { return want >= 0 ? want : loading >= 0 ? loading : current; }

uint32_t& EngineLink::drivenNow()
{
    const int at = targetPlace();
    return set.has (at) ? set.places[(size_t) at]->driven : looseDriven;
}

void EngineLink::takeHostMoves()
{
    // The patch first: a slot moved at the same moment is moved in the patch it switches to.
    if (const auto n = host.patch.moves.load(); n != patchMoves)
    {
        patchMoves = n;
        const int at = placeOfValue (host.patch.live.load());
        if (at >= 0)
            requestLoad (at);
    }
    for (int i = 0; i < kSlots; ++i)
        if (const auto n = host.slots[(size_t) i].moves.load(); n != slotMoves[(size_t) i])
        {
            slotMoves[(size_t) i] = n;
            slotSaid[(size_t) i] = host.slots[(size_t) i].live.load();
            auto& driven = drivenNow();
            if ((driven & (1u << i)) == 0)
            {
                driven |= 1u << i;
                told.push_back ([this] { listener.stateChanged(); });
            }
            // a patch the host drives belongs to its project; one whose name the
            // project has already waits for the person to say which copy to keep
            if (link == View::Link::live && targetPlace() < 0 && ! placing && ! slots[(size_t) i].isEmpty()
                && set.find (patchName) < 0)
                place();
            changed();
        }
        else
            slotSaid[(size_t) i] = host.slots[(size_t) i].live.load();
}

juce::var EngineLink::lanesNow (uint32_t mask, double now)
{
    // A slot the host has not moved in this patch is let go, so the patch's own
    // value stands; one never fed has no lane to let go. Each says when it was
    // read, so of two messages on two sockets the newer stands.
    fedMask = mask;
    fedAt = now;
    fed |= mask;
    auto* lanes = new juce::DynamicObject();
    const juce::var held (lanes);
    for (int i = 0; i < kSlots; ++i)
        if ((fed & (1u << i)) != 0)
        {
            fedValue[(size_t) i] = slotSaid[(size_t) i];
            lanes->setProperty (juce::String (i + 1),
                                juce::Array<juce::var> { (mask & (1u << i)) != 0 ? juce::var (fedValue[(size_t) i]) : juce::var(), now });
        }
    return held;
}

juce::var EngineLink::transportNow (double now)
{
    if (! host.followTempo.load())
        return {};
    Transport t;
    {
        const juce::SpinLock::ScopedLockType guard (host.transportLock);
        t = host.transport;
    }
    // a host that has stopped calling has a playhead nobody can vouch for, and
    // the engine lets go of a transport it stops hearing
    if (t.at <= 0 || now - t.at >= kBlockGoneS)
        return {};
    toldAt = t.at;
    return object ({ { "bpm", t.bpm }, { "ppq", t.ppq }, { "bar", t.bar }, { "at", t.at },
                     { "meter", juce::Array<juce::var> { t.num, t.den } }, { "playing", t.playing } });
}

void EngineLink::feedLanes (double now)
{
    // Every message carries every lane, and the transport, since the socket keeps only the newest.
    const uint32_t mask = drivenNow();
    bool moved = mask != fedMask;
    for (int i = 0; i < kSlots && ! moved; ++i)
        moved = (mask & (1u << i)) != 0
                && ! juce::exactlyEqual (fedValue[(size_t) i], slotSaid[(size_t) i]);
    if (host.followTempo.load() && ! moved)
    {
        const juce::SpinLock::ScopedLockType guard (host.transportLock);
        moved = ! juce::exactlyEqual (host.transport.at, toldAt) && now - fedAt >= kTransportS;
    }
    if (! moved && now - fedAt < kFedAgainS)
        return;
    const auto transport = transportNow (now);
    if ((fed | mask) == 0 && ! transport.isObject())
        return;
    const auto message = object ({ { "lanes", lanesNow (mask, now) } });
    if (transport.isObject())
        message.getDynamicObject()->setProperty ("transport", transport);
    Sockets::send (io->lanes, io->key + text (message));
}

void EngineLink::map (int slot, const juce::String& id)
{
    post ([this, slot, id] {
        if (! ready || deck.isEmpty() || loading >= 0 || ! juce::isPositiveAndBelow (slot, kSlots))
            return;
        if (slots[(size_t) slot] == juce::StringArray (id))
            return;
        // One batch, so a param the engine refuses leaves the slot on what it
        // had. `position` at depth 1: the slot is the param's fader, end to end.
        juce::Array<juce::var> out;
        for (auto& was : slots[(size_t) slot])
            out.add (object ({ { "verb", "unroute" }, { "id", was }, { "source", laneOf (slot) } }));
        out.add (object ({ { "verb", "route" }, { "id", id }, { "source", laneOf (slot) }, { "op", "position" }, { "depth", 1.0 } }));
        batch ("map slot " + juce::String (slot + 1), out,
               [this, slot, id] (const juce::var&, const juce::String& refusal, const juce::String&) {
                   words = refusal;
                   changed();
                   snapDue = textDue = true;
                   if (refusal.isNotEmpty())
                       return;
                   for (auto& s : slots) // a param has one performer: a slot that had it has it no more
                       s.removeString (id);
                   slots[(size_t) slot] = { id };
                   drivenNow() &= ~(1u << slot);
                   const auto it = norms.find (id);
                   const float norm = it != norms.end() ? it->second : 0.0f;
                   told.push_back ([this, slot, norm] { listener.slotMapped (slot, norm); });
                   if (current < 0)
                       place();
                   else
                       textAt = -1e9; // read the patch's text back now
               },
               lanesNow (drivenNow() & ~(1u << slot), seconds())); // let go: the value is the old param's
    });
}

void EngineLink::unmap (int slot)
{
    post ([this, slot] {
        if (! ready || loading >= 0 || ! juce::isPositiveAndBelow (slot, kSlots) || slots[(size_t) slot].isEmpty())
            return;
        juce::Array<juce::var> out;
        for (auto& id : slots[(size_t) slot])
            out.add (object ({ { "verb", "unroute" }, { "id", id }, { "source", laneOf (slot) } }));
        batch ("unmap slot " + juce::String (slot + 1), out,
               [this, slot] (const juce::var&, const juce::String& refusal, const juce::String&) {
                   words = refusal;
                   if (refusal.isEmpty())
                   {
                       slots[(size_t) slot].clear();
                       drivenNow() &= ~(1u << slot);
                       textAt = -1e9;
                   }
                   snapDue = textDue = true;
                   changed();
               });
    });
}

void EngineLink::letGo (int slot)
{
    post ([this, slot] {
        if (! juce::isPositiveAndBelow (slot, kSlots))
            return;
        drivenNow() &= ~(1u << slot);
        told.push_back ([this] { listener.stateChanged(); });
        changed();
    });
}

void EngineLink::tookHold (int slot)
{
    if (juce::isPositiveAndBelow (slot, kSlots) && ! host.offline.load())
        host.slots[(size_t) slot].moves.fetch_add (1);
}

// ---- the set ----

void EngineLink::requestLoad (int at)
{
    if (! set.has (at))
        return;
    set.last = at;
    want = at; // a sweep across the set loads where it stops, not every patch on the way
    changed();
}

void EngineLink::loadPatch (int at)
{
    post ([this, at] { requestLoad (at); });
}

void EngineLink::pumpLoad()
{
    if (loading >= 0 || want < 0 || placing || deck.isEmpty())
        return;
    const int at = std::exchange (want, -1);
    if (at == current || ! set.has (at))
        return;
    if (current >= 0)
        askPatchText(); // what was edited in the patch being left, ahead of the load
    loading = at;
    changed();
    batch ("patch " + set.places[(size_t) at]->name,
           { object ({ { "verb", "patch_in" }, { "id", "" }, { "patch", set.places[(size_t) at]->text }, { "air", true } }) },
           [this, at] (const juce::var& r, const juce::String& refusal, const juce::String&) {
               loading = -1;
               words = refusal;
               snapDue = descDue = true;
               changed();
               if (refusal.isNotEmpty() || ! set.has (at))
                   return;
               current = at;
               patchName = set.places[(size_t) at]->name;
               slots = slotsOfPatch (set.places[(size_t) at]->text);
               loadAt = r["results"][0]["load"];
               if (auto* missing = r["results"][0]["missing"].getArray(); missing != nullptr && ! missing->isEmpty())
                   words = patchName + ": " + juce::String (missing->size()) + " of its params are not in this build";
               told.push_back ([this] {
                   listener.namesChanged();
                   listener.stateChanged();
               });
           },
           lanesNow (drivenNow(), seconds())); // no slot moves the new patch by the value it had in the old
}

void EngineLink::askPatchText (std::function<void()> then)
{
    textDue = false;
    textAsked = true;
    textAt = seconds();
    batch ({}, { object ({ { "verb", "patch_out" }, { "id", "" } }) },
           [this, at = current, then = std::move (then)] (const juce::var& r, const juce::String& refusal, const juce::String&) {
               textAsked = false;
               if (refusal.isNotEmpty())
               {
                   words = refusal;
                   changed();
               }
               else
                   onPatchText (r["results"][0]["name"].toString(), r["results"][0]["patch"].toString(), at,
                                r["results"][0]["load"]);
               if (then)
                   then();
           });
}

void EngineLink::onPatchText (const juce::String& name, const juce::String& doc, int at, int load)
{
    if (at == current)
    {
        liveText = doc;
        liveLoad = load;
    }
    if (at >= 0)
    {
        if (! set.has (at))
            return;
        auto& p = *set.places[(size_t) at];
        if (name == p.name && (load == loadAt || p.text == doc))
        {
            if (at == current)
                loadAt = load;
            if (p.text != doc)
            {
                p.text = doc;
                told.push_back ([this] { listener.stateChanged(); });
            }
            return;
        }
        // another patch loaded on the panel, or this one again from the library:
        // the project's own copy is left as it was
        if (at != current)
            return;
        detach();
    }
    if (current >= 0)
        return;
    const int same = set.find (name);
    if (same >= 0 && set.places[(size_t) same]->text == doc)
    {
        current = set.last = same;
        loadAt = load;
        changed();
    }
}

void EngineLink::detach()
{
    current = -1;
    looseDriven = 0;
    changed();
    told.push_back ([this] { listener.namesChanged(); });
}

void EngineLink::addPatch()
{
    post ([this] {
        if (ready && current < 0 && loading < 0 && ! placing)
            place();
    });
}

void EngineLink::place()
{
    const int same = set.find (patchName);
    const int at = same >= 0 ? same : set.firstFree();
    if (at < 0)
    {
        words = "The set is full: take a patch out first";
        changed();
        return;
    }
    placing = true;
    const auto keep = [this, at] {
        askPatchText ([this, at] {
            placing = false;
            const auto name = juce::JSON::parse (liveText)["name"].toString();
            if (liveText.isEmpty() || current >= 0)
                return;
            const uint32_t was = set.has (at) ? set.places[(size_t) at]->driven : 0;
            set.places[(size_t) at] = Patch { name, liveText, was | looseDriven };
            looseDriven = 0;
            current = set.last = at;
            loadAt = liveLoad;
            snapDue = true;
            changed();
            told.push_back ([this, at] {
                listener.patchPlaced (at);
                listener.namesChanged();
                listener.stateChanged();
            });
        });
    };

    // the slots stay on the params they had, where this patch has them too
    const int donor = same >= 0 ? same : set.last;
    juce::Array<juce::var> routes;
    SlotMap after = slots;
    if (set.has (donor))
        for (auto& [slot, id] : carried (slotsOfPatch (set.places[(size_t) donor]->text), slots,
                                         [this] (const juce::String& pid) { return info (pid) != nullptr && owners.count (pid) == 0; }))
        {
            routes.add (object ({ { "verb", "route" }, { "id", id }, { "source", laneOf (slot) }, { "op", "position" }, { "depth", 1.0 } }));
            after[(size_t) slot].add (id);
        }
    liveText.clear();
    if (routes.isEmpty())
        keep();
    else
        batch ("slots", routes, [this, keep, after] (const juce::var&, const juce::String& refusal, const juce::String&) {
            words = refusal;
            if (refusal.isEmpty())
                slots = after;
            keep();
        });
}

void EngineLink::removePatch (int at)
{
    post ([this, at] {
        if (! set.has (at))
            return;
        if (at == current || at == loading)
            detach();
        if (at == want)
            want = -1;
        if (at == set.last)
            set.last = -1;
        set.places[(size_t) at].reset();
        changed();
        told.push_back ([this] {
            listener.namesChanged();
            listener.stateChanged();
        });
    });
}

void EngineLink::takeOver()
{
    holder.store (this);
    post ([this] {
        if (link == View::Link::live)
            return;
        disconnect (link, words, 0); // a hello that waits may be on its way
        taking = restore = true;
    });
}

// ---- the project ----

PatchSet EngineLink::patchSet() const
{
    const std::scoped_lock held (lock);
    return set;
}

void EngineLink::openProject (PatchSet opened)
{
    const std::scoped_lock held (lock);
    set = std::move (opened);
    current = loading = want = -1;
    looseDriven = 0;
    // what the host restores is where things were, not a move
    patchMoves = host.patch.moves.load();
    for (int i = 0; i < kSlots; ++i)
    {
        slotMoves[(size_t) i] = host.slots[(size_t) i].moves.load();
        slotSaid[(size_t) i] = host.slots[(size_t) i].live.load();
    }
    projectOpened = true;
    if (ready && deck.isNotEmpty())
    {
        projectOpened = false;
        requestLoad (set.last);
    }
    changed();
}

View EngineLink::view() const
{
    const std::scoped_lock held (lock);
    View v;
    v.link = link;
    v.words = words;
    v.patch = ready ? patchName : juce::String();
    v.dirty = dirty;
    v.current = link == View::Link::live ? current : -1;
    v.loading = loading >= 0 ? loading : want;
    v.sameNameInSet = set.find (patchName) >= 0;
    for (int i = 0; i < kPatches; ++i)
        if (set.has (i))
            v.places.push_back ({ i, set.places[(size_t) i]->name });
    v.catalog = catalog;
    v.owners = owners;
    const uint32_t driven = set.has (current) ? set.places[(size_t) current]->driven : looseDriven;
    for (int i = 0; i < kSlots; ++i)
    {
        auto& s = v.slots[(size_t) i];
        s.ids = slots[(size_t) i];
        s.driven = (driven & (1u << i)) != 0;
        if (s.ids.isEmpty())
            continue;
        s.label = s.ids[0];
        if (auto* p = info (s.ids[0]))
        {
            s.present = true;
            s.label = p->label;
            s.group = p->group;
            s.kind = p->kind;
            s.choices = p->choices;
        }
        if (const auto it = readings.find (s.ids[0]); it != readings.end())
        {
            s.norm = it->second.norm;
            s.eff = it->second.eff;
            s.modulated = it->second.modulated;
            s.text = it->second.text;
        }
    }
    return v;
}
} // namespace hs
