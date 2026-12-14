# The transport spike: ZeroMQ against gRPC (plan 104, P0.5)

**Recommendation: confirm ZeroMQ.** The two transports cost the frame thread
the same. That cost is the JSON codec, not the transport. ZeroMQ wins
everywhere the transport itself shows:

- **No Python thread.** Its socket I/O runs in libzmq's C thread, at under
  2 % of a core with four clients. gRPC puts Python worker threads on the
  GIL: 21 % of a core at four clients, and 20 threads where ZeroMQ has 3.
- **A 6× faster round trip from Python, and 3× from C++.**
- **Half the wait for a reply against the 60 Hz frame.**
- **Feeds that really are latest-wins after a stall.**

gRPC's one strength, a typed schema across languages, is not something the
protocol wants: `hyperspace.control/1` owns its encoding and names no
transport (§3.8).

All numbers below are **[M, Linux]**: a 4-vCPU cloud VM running Ubuntu 24.04,
Python 3.14.6 with the GIL on, pyzmq 27.3.0 (libzmq 4.3.5), grpcio 1.86.0,
and grpc++ 1.51 for the C++ client. The VM is noisy: the frame's own work
reaches 8–10 ms at p99 against its 6 ms p50, with no client attached. The owner's M3 Max is the
target, so run the Mac command below and compare.
Raw summary: [`transport-spike-linux.json`](transport-spike-linux.json).

## What was built

`tools/transport_spike/` (spike code, not the product):

- `wire.py`: the protocol's messages (`hello`, `welcome`/`refusal`,
  `subscribe`, `batch`/`reply`, `event`, `feed`), a JSON codec, and the
  per-user discovery file (mode 0600, endpoint plus token). It names no
  transport.
- `engine.py`: a stub engine with a 60 Hz frame on one thread. Each frame
  runs 6 ms of pure-Python work, calibrated as a fixed iteration count, to
  stand in for the render. Then comes the boundary: drain at most 256
  messages, land each batch whole, reply, publish one event per batch, and
  publish each session's feed of 200 ids, every one changed every frame.
- `zmq_side.py`, `grpc_side.py`: one server and one minimal Python client
  per transport.
- `control.proto`: gRPC's service. Its `Msg` carries the codec's bytes, so
  both transports move identical payloads.
- `cpp/`: a minimal C++ client per transport (cppzmq; grpc++), standing in
  for the JUCE plugin. Each checks that a wrong token is refused, says
  hello, sends batches and follows its feed.
- `spike.py bench`: runs everything below in separate processes and writes
  the JSON. `spike.py table RESULT.json` prints these tables from any run's
  JSON.

Every client sends batches of 8 `set`s at 30 a second on average, with
randomised intervals so they don't lock to the frame. It subscribes to all
200 ids and reads every event. A wrong token gets `refusal: the token does
not match`, and a batch before `hello` gets `refusal: say hello first`, on
both transports and from Python and C++ (R7).

## The numbers [M, Linux]

### Round trip of a batch

The engine in echo mode (no frame: it blocks on the transport and answers at
once), 20 000 batches one after another, µs:

| | ZeroMQ p50 / p99 / p99.9 | gRPC p50 / p99 / p99.9 |
|---|---|---|
| Python client, Unix socket (`ipc://` / `unix:`) | **141 / 495 / 1138** | 845 / 1613 / 3333 |
| Python client, TCP loopback | 137 / 401 / 1144 | 850 / 1758 / 3294 |
| C++ client, Unix socket | 150 / 432 / 1275 | 487 / 1382 / 2683 |

Against the real 60 Hz frame, a batch waits for the next drain. Python
client, ms:

| | ZeroMQ p50 / p99 | gRPC p50 / p99 |
|---|---|---|
| batch → reply | **8.7 / 17.6** | 15.3 / 24.9 |

With ZeroMQ that wait is the expected half frame. With gRPC the reply then
waits again: the worker thread holding the RPC needs the GIL, and the frame
thread holds it through its work, for up to the 5 ms switch interval.

### The frame thread's cost, and what runs beside it

Ten seconds at 60 Hz per row:

| Clients | ZeroMQ: boundary ms on the frame thread, p50 / p99 / p99.9 | gRPC: same | ZeroMQ: CPU off the frame thread, % of one core | gRPC: same | ZeroMQ: engine threads, RSS MB | gRPC: same |
|---|---|---|---|---|---|---|
| 0 | 0.03 / 0.06 / 1.17 | 0.01 / 0.03 / 0.05 | 0.0 | 0.07 | 3, 46.3 | 8, 49.2 |
| 1 | 0.18 / 0.42 / 0.76 | 0.14 / 0.40 / 0.53 | 0.58 | 5.09 | 3, 46.6 | 11, 49.5 |
| 2 | 0.32 / 0.65 / 1.03 | 0.29 / 0.81 / 2.44 | 0.9 | 9.92 | 3, 46.9 | 14, 49.9 |
| 4 | 0.50 / 1.07 / 2.22 | 0.50 / 1.28 / 1.88 | **1.53** | **20.66** | **3**, 47.3 | **20**, 50.4 |

- **The frame-thread cost is the same for both**, about 0.12 ms per client
  per frame. Two thirds of it is encoding the 200-id feed as JSON: at four
  clients the codec takes 0.31 ms of the 0.50 ms p50.
- **That is a codec decision, not a transport one.** The engine could encode
  once for clients with the same set, send only changed ids (§3.1 already
  says so), or use msgpack.
- **ZeroMQ's sends cost the frame thread only the enqueue.** libzmq's own
  I/O thread does the socket work in C. That is the 1.5 %, and it never
  takes the GIL.
- **gRPC's I/O runs in Python worker threads.** Every open stream holds a
  worker for its whole life, so the engine needs two per client plus some
  for calls. Those threads take the GIL: 5 % of a core per client, all of
  it competing with the frame.
- **The frame's own work did not visibly stretch** under either transport,
  at this VM's noise level. The GIL cost shows up as the slower replies
  above instead.

### The fast feed and its jitter

Four clients, each with its own 200-id feed at 60 Hz:

| | ZeroMQ | gRPC |
|---|---|---|
| sent → read by the client, ms p50 / p99 / p99.9 | **0.40 / 1.23 / 5.27** | 1.35 / 2.94 / 9.77 |
| interval between reads, ms p1 / p50 / p99 | 12.5 / 16.7 / 20.6 | 12.3 / 16.6 / 21.3 |
| frames skipped, all four clients | 0 | 0 |
| Python client: threads, RSS MB, CPU % | 3, 46.7, 3.4 | 10, 49.5, 5.1 |

The interval's spread is the stub frame's own timing on this VM, and it is
the same for both. The transport's contribution to the jitter is the
latency's spread, which for ZeroMQ is under half of gRPC's.

### A stalled client

Three clients. After 4 s the third one either stops reading (it stays
connected and its process runs) or is stopped with SIGSTOP. "Before" is
1.5–4 s; "during" runs from 5 s to the end of the stall.

| | ZeroMQ | gRPC |
|---|---|---|
| stops reading: frame boundary ms p99, before → during | 0.69 → 0.84 | 1.15 → 0.84 |
| stops reading: other clients' feed latency p99 ms, before → during | 1.23 → 0.84 | 4.82 → 2.60 |
| stops reading: engine RSS MB, before → end | 46.8 → 47.0 | 50.1 → 50.3 |
| SIGSTOP: frame boundary ms p99, before → during | 0.71 → 1.10 | 0.76 → 1.13 |
| SIGSTOP: other clients' feed latency p99 ms, before → during | 0.97 → 1.11 | 2.48 → 3.58 |
| SIGSTOP: engine RSS MB, before → end | 46.8 → 47.0 | 50.0 → 50.2 |
| resumed after 7 s stopped: stale feeds read before the newest; ms until fresh | **6; 1.9** | 45; 14.7 |

- **Neither transport lets a stalled client hurt the frame or the other
  clients.** The changes above are within this VM's run-to-run noise, and
  memory stays flat.
- **Memory is bounded by settings, not by luck.** ZeroMQ: an events SNDHWM
  of 10 000 per subscriber, a feed SNDHWM of 4, CONFLATE on the client's
  feed socket, and ROUTER_MANDATORY with NOBLOCK so that a reply to a full
  or gone peer fails at once and is counted. gRPC: a 10 000-event deque and
  a one-slot feed per session.
- **Past the event bound, that client alone loses the oldest events.** It
  sees a gap in `seq` and asks for a snapshot. These runs stayed under the
  bound: the stalled client's events arrived complete and in order.
- **Only ZeroMQ is latest-wins end to end.** gRPC's one-slot feed only helps
  once the stream blocks. Until then HTTP/2 buffers up to its flow-control
  window, about 45 feeds here, and a resumed client reads all of them
  before the newest. ZeroMQ's conflating SUB hands over the newest after a
  handful that were already in the kernel's socket buffer.

### Effort, and the C++ client

| | ZeroMQ | gRPC |
|---|---|---|
| Python client, lines of code (no comments) | 85, one thread polling 3 sockets | 66 plus a 10-line `.proto` and a codegen step; 2 threads for the 2 streams |
| C++ client, lines of code | 61 | 53 plus the `.proto` and protoc and grpc_cpp_plugin in CMake |
| C++ build, s; binary, KB (linked dynamically) | 5.1; 224 | 7.0; 450 |
| C++ packages (apt, Ubuntu 24.04) | `libzmq3-dev cppzmq-dev` | `libgrpc++-dev protobuf-compiler-grpc libprotobuf-dev` (it brings in abseil, c-ares, re2 and protobuf) |
| C++ client reads its 60 Hz feed for 3 s | 181 reads, 0 frames skipped | 180 reads, 0 skipped |
| Server in Python | the frame thread polls; no thread | a thread pool sized ≥ 2 per client + calls; queues and condition variables to meet the frame |
| Hot reload | the sockets are plain objects on the server | generated `_pb2` modules plus a live thread pool to keep across a reload |

Both C++ clients built and ran here. Every package installed: pip for the
Python side in a scratch venv, apt for the C++ side.

gRPC's client code is shorter because the stub hides the framing. Its real
costs come before the code: the schema, codegen in two build systems, and
a dependency that brings abseil into the plugin. The JUCE plugin would
carry that into every DAW.

## The recommendation, in detail

**Confirm ZeroMQ.** The deciding numbers [M, Linux]:

- **The engine needs no thread of its own.** I/O off the frame thread is
  1.5 % of a core in C at four clients, against 20.7 % in Python threads
  under the GIL for gRPC.
- **The round trip** is 141 µs p50 against 845 µs from Python, and 150 µs
  against 487 µs from C++.
- **Against the frame**, a batch is answered in 8.7 ms p50 against 15.3 ms.
- **Feed latency** is 0.40 / 1.23 ms (p50 / p99) against 1.35 / 2.94 ms.
- **After a stall**, a client reads 6 stale feeds against 45.

The frame thread's own cost is a tie, at about 0.12 ms per client per frame,
and the codec decides it, not the transport.

**Socket patterns per channel:**

| Channel | Engine | Client | Options |
|---|---|---|---|
| `hello`, `batch`/`reply`, `subscribe`, `snapshot` | ROUTER | DEALER | ROUTER_MANDATORY; recv and send with NOBLOCK, at most `MAX_MESSAGES` a frame; the session is keyed by the ROUTER identity, and the token is checked on `hello` |
| events | PUB | SUB | one topic for the broadcast; SNDHWM/RCVHWM ≈ 10 000; `seq` makes a gap visible, and a gap means "ask for a snapshot". If roles ever filter events, send per session with the session-id topic, as for feeds |
| fast feeds | PUB | SUB with CONFLATE=1 | the topic is the session id, so PUB filters per client and each client gets only its own ids; SNDHWM small (4); single-part messages, which CONFLATE needs |
| fast ingest (R3, not raced here) | PULL | PUSH | the engine drains it at step 8, capped, and keeps the newest value per lane; no CONFLATE on PULL, because it would conflate across lanes and clients |

`ipc://` socket files go in a directory of mode 0700, with the token in a
file of mode 0600 beside them. That is R7 on one machine. `tcp://` with
CURVE comes later.

**Does the engine need a thread?** No. The frame thread polls ROUTER with
NOBLOCK and sends with NOBLOCK, exactly as `osc.OscDevice.poll` does,
capped per frame. libzmq runs one I/O thread of its own in C; the engine
process has 3 OS threads however many clients are attached. If gRPC were
chosen it would force a pool: 8 threads idle, 20 at four clients, all
taking the GIL.

**What does a slow client cost?** Nothing measurable to the frame or to the
other clients. Its memory is bounded per client, at about 1.5 MB of queued
events at the 10 000 HWM plus four feeds and the kernel's socket buffer.
Past that bound it loses old events, sees the gap and re-snapshots. Its
replies fail at once and are counted rather than blocking.

**For P1.5 and P2.1:**

- Keep the JSON codec, and measure msgpack only if a real feed's encode
  shows on the Mac.
- Encode a feed once per distinct id set.
- Send only the ids that changed.

## Not measured, or measured differently

- **The owner's Mac.** These are Linux numbers. Run the command below.
- **gRPC with typed protobuf messages, or with `grpc.aio`.** Typed messages
  would cut its codec cost but make the protocol a gRPC schema. `aio` still
  puts a Python thread on the GIL for the event loop.
- **The C++ ping-pong against the 60 Hz frame** locks to one frame per
  batch (16.7 ms), because each batch leaves right after the last drain.
  Only its feed is reported.
- **The C++ gRPC client used apt's grpc++ 1.51** against grpcio 1.86 in
  Python. They interoperate; Homebrew's will be newer.
- **WebSocket** was not raced (§3.8: browsers come through a bridge).
- **Ingest (R3)** was not raced. The pattern above follows from the feed
  results.

## Run it on the Mac

From the repository's `hyperspace-python/` folder:

```sh
brew install zeromq cppzmq grpc nlohmann-json cmake pkg-config && .venv/bin/python tools/transport_spike/spike.py bench --cpp --out docs/plans/assets/104-engine-boundary/transport-spike-mac.json
```

It takes about 5 minutes. The first run makes a scratch venv at
`~/.cache/hyperspace-transport-spike/venv` with pyzmq, grpcio, grpcio-tools
and psutil; the project's venv and `pyproject.toml` are not touched. Without
the Homebrew packages, the Python measurements still run and the JSON
records why the C++ build failed. Then print these tables from it:

```sh
python3 tools/transport_spike/spike.py table docs/plans/assets/104-engine-boundary/transport-spike-mac.json
```
