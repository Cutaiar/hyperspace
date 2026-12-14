"""The transport spike: ZeroMQ against gRPC for `hyperspace.control/1`, on one machine.

    python tools/transport_spike/spike.py bench --out RESULT.json [--cpp] [--quick]
    python tools/transport_spike/spike.py engine --transport zmq --disc FILE ...
    python tools/transport_spike/spike.py client --disc FILE --mode load ...

`bench` runs every measurement and writes one JSON summary. It needs pyzmq,
grpcio, grpcio-tools and psutil. When the running Python lacks them it makes
a scratch venv beside the cache (`--venv`), installs them there and runs
itself again with that venv's Python, so the project's own venv and
`pyproject.toml` are left alone. `--cpp` also builds and runs the C++
clients in `cpp/` when cmake, libzmq, cppzmq, grpc++ and nlohmann-json are
installed, and records why when they are not.
"""

from __future__ import annotations

import argparse
import itertools
import json
import os
import platform
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
NEEDS = ["pyzmq", "grpcio", "grpcio-tools", "psutil"]
RESUME_BEFORE_END = 3.0    # a SIGSTOPped client is resumed this long before the run ends
STALE_MS = 50.0            # a feed older than this when read is a backlog, not the newest
DEFAULT_VENV = Path.home() / ".cache" / "hyperspace-transport-spike" / "venv"


def _have_deps() -> bool:
    try:
        import grpc  # noqa: F401
        import grpc_tools  # noqa: F401
        import psutil  # noqa: F401
        import zmq  # noqa: F401
    except ImportError:
        return False
    return True


def _bootstrap(venv: Path) -> None:
    py = venv / "bin" / "python"
    if not py.exists():
        print(f"making a scratch venv at {venv}", file=sys.stderr)
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)
    subprocess.run([str(py), "-m", "pip", "install", "-q", *NEEDS], check=True)
    os.execv(str(py), [str(py), str(Path(__file__).resolve()), *sys.argv[1:]])


def _server(transport: str, kind: str, rundir: Path):
    if transport == "zmq":
        from zmq_side import ZmqServer
        return ZmqServer(kind, rundir)
    from grpc_side import GrpcServer
    return GrpcServer(kind, rundir)


def _client(disc: dict, token: str | None = None):
    if disc["transport"] == "zmq":
        from zmq_side import ZmqClient
        return ZmqClient(disc, token)
    from grpc_side import GrpcClient
    return GrpcClient(disc, token)


# --- processes ----------------------------------------------------------------

def cmd_engine(a) -> None:
    import engine
    import wire
    rundir = Path(a.disc).parent
    server = _server(a.transport, a.kind, rundir)
    token = wire.new_token()
    wire.write_discovery(Path(a.disc), server.endpoint(), token)
    engine.run(server, token, a.hz, a.t0_ns, a.seconds, a.work_ms, Path(a.out))


class Recorder:
    """What a client saw: round trips, feeds (arrival, frame, sent) and event seqs."""

    def __init__(self, ids: list[str], cmds: int):
        self.ids = ids
        self.cmds = cmds
        self.rtts: list[int] = []
        self.feeds: list[list[int]] = []
        self.event_seqs: list[int] = []

    def batch(self, bid: int) -> dict:
        n = len(self.ids)
        return {"op": "batch", "id": bid,
                "cmds": [{"verb": "set", "pid": self.ids[(bid * 7 + k) % n], "value": (bid % 100) / 100}
                         for k in range(self.cmds)]}

    def rtt(self, ns: int) -> None:
        self.rtts.append(ns)

    def feed(self, now_ns: int, msg: dict) -> None:
        self.feeds.append([now_ns, msg["frame"], msg["t_ns"]])

    def event(self, msg: dict) -> None:
        self.event_seqs.append(msg["seq"])


def cmd_client(a) -> None:
    import psutil
    import wire
    disc = wire.read_discovery(Path(a.disc))
    out: dict = {"mode": a.mode}
    if a.mode == "auth":
        bad = _client(disc, token="0" * 32)
        r = bad.hello()
        out["bad_token"] = r
        bad.close()
        good = _client(disc)
        no_hello = good.call({"op": "batch", "id": 1, "cmds": []})
        out["batch_before_hello"] = no_hello
        out["good_token"] = good.hello().get("op")
        good.close()
        Path(a.out).write_text(json.dumps(out))
        return
    rec = Recorder(wire.feed_ids(), a.cmds)
    c = _client(disc)
    t = time.perf_counter()
    welcome = c.hello()
    out["hello_ms"] = (time.perf_counter() - t) * 1e3
    assert welcome.get("op") == "welcome", welcome
    cpu0 = time.process_time()
    if a.mode == "echo":
        rec_warm = Recorder(rec.ids, a.cmds)
        c.run_echo(min(500, a.n), rec_warm)
        c.run_echo(a.n, rec)
    else:
        c.subscribe(rec.ids)
        stall = a.t0_ns + int(a.stall_at * 1e9) if a.stall_at is not None else None
        try:
            c.run_load(a.rate, a.t0_ns + int(a.seconds * 1e9), stall, rec)
        except Exception as exc:  # noqa: BLE001 - a stopped client wakes to a gone engine
            out["error"] = repr(exc)[:300]
    out["cpu_s"] = time.process_time() - cpu0
    out["rss"] = psutil.Process().memory_info().rss
    out["threads"] = psutil.Process().num_threads()
    out.update(rtts=rec.rtts, feeds=rec.feeds, event_seqs=rec.event_seqs)
    c.close()
    Path(a.out).write_text(json.dumps(out))


# --- statistics ---------------------------------------------------------------

def pct(xs: list[float], *ps: float) -> dict:
    if not xs:
        return {}
    s = sorted(xs)
    n = len(s)
    out = {f"p{p:g}": round(s[min(n - 1, int(p / 100 * n))], 4) for p in ps}
    out["mean"] = round(statistics.fmean(s), 4)
    out["max"] = round(s[-1], 4)
    out["n"] = n
    return out


def engine_window(e: dict, lo_ns: int, hi_ns: int) -> dict:
    fr = [f for f in e["frames"] if lo_ns <= f[0] < hi_ns]
    if not fr:
        return {}
    return {
        "frames": len(fr),
        "boundary_ms": pct([f[3] for f in fr], 50, 99, 99.9),
        "io_ms": pct([f[4] for f in fr], 50, 99),
        "codec_ms": pct([f[5] for f in fr], 50, 99),
        "work_ms": pct([f[2] for f in fr], 50, 99),
        "late_ms": pct([f[1] for f in fr], 50, 99, 99.9),
        "late_over_2ms": sum(1 for f in fr if f[1] > 2.0),
    }


def feed_window(c: dict, lo_ns: int, hi_ns: int) -> dict:
    fs = [f for f in c["feeds"] if lo_ns <= f[0] < hi_ns]
    if len(fs) < 3:
        return {"feeds": len(fs)}
    gaps = [(b[0] - a[0]) / 1e6 for a, b in itertools.pairwise(fs)]
    skipped = sum(max(0, b[1] - a[1] - 1) for a, b in itertools.pairwise(fs))
    return {
        "feeds": len(fs),
        "skipped_frames": skipped,
        "latency_ms": pct([(f[0] - f[2]) / 1e6 for f in fs], 50, 99, 99.9),
        "interval_ms": pct(gaps, 1, 50, 99, 99.9),
        "jitter_ms_sd": round(statistics.pstdev(gaps), 4),
    }


def resumed_feed(c: dict, lo_ns: int, hi_ns: int) -> dict:
    """What a client stopped and then resumed reads first: the newest feed, or a backlog."""
    fs = [f for f in c["feeds"] if lo_ns <= f[0] < hi_ns]
    if not fs:
        return {"feeds": 0}
    ages = [(f[0] - f[2]) / 1e6 for f in fs]
    fresh = next((i for i, a in enumerate(ages) if a < STALE_MS), len(ages))
    return {"feeds": len(fs), "stale_feeds_read_first": fresh,
            "first_feed_age_ms": round(ages[0], 2),
            "ms_until_fresh": round((fs[min(fresh, len(fs) - 1)][0] - lo_ns) / 1e6, 2),
            "latency_ms_after_catch_up": pct(ages[fresh:], 50, 99)}


def event_summary(c: dict) -> dict:
    s = c["event_seqs"]
    gaps = sum(max(0, b - a - 1) for a, b in itertools.pairwise(s))
    return {"events": len(s), "missed_in_gaps": gaps, "in_order": all(b > a for a, b in itertools.pairwise(s))}


def mem_summary(e: dict, lo_ns: int = 0, hi_ns: int = 1 << 62) -> dict:
    m = [x for x in e["mem"] if lo_ns <= x[0] < hi_ns] or e["mem"]
    return {"rss_mb_first": round(m[0][1] / 2**20, 1), "rss_mb_last": round(m[-1][1] / 2**20, 1),
            "rss_mb_max": round(max(x[1] for x in m) / 2**20, 1), "threads": max(x[2] for x in m)}


# --- the bench ----------------------------------------------------------------

class Run:
    def __init__(self, root: Path, name: str):
        self.dir = root / name
        self.dir.mkdir(mode=0o700)
        self.disc = self.dir / "endpoint.json"
        self.procs: list[subprocess.Popen] = []

    def py(self, *args: str) -> subprocess.Popen:
        p = subprocess.Popen([sys.executable, str(HERE / "spike.py"), *args])
        self.procs.append(p)
        return p

    def wait_disc(self, timeout: float = 20.0) -> None:
        end = time.monotonic() + timeout
        while not self.disc.exists():
            if time.monotonic() > end:
                raise TimeoutError("the engine did not write its endpoint file")
            time.sleep(0.02)
        time.sleep(0.05)

    def finish(self, timeout: float = 60.0) -> None:
        for p in self.procs:
            try:
                p.wait(timeout)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
            if p.returncode:
                raise RuntimeError(f"{p.args} exited {p.returncode}")

    def load(self, name: str) -> dict:
        return json.loads((self.dir / name).read_text())


def start_engine(run: Run, transport: str, kind: str, hz: float, seconds: float, work_ms: float,
                 lead_s: float = 1.5) -> int:
    t0 = time.monotonic_ns() + int(lead_s * 1e9)
    run.py("engine", "--transport", transport, "--kind", kind, "--disc", str(run.disc), "--hz", str(hz),
           "--t0-ns", str(t0), "--seconds", str(seconds), "--work-ms", str(work_ms),
           "--out", str(run.dir / "engine.json"))
    run.wait_disc()
    return t0


def bench_echo(root: Path, transport: str, kind: str, n: int) -> dict:
    run = Run(root, f"{transport}-{kind}-echo")
    t0 = start_engine(run, transport, kind, 0, 600, 0, lead_s=0)
    c = run.py("client", "--disc", str(run.disc), "--mode", "echo", "--n", str(n),
               "--out", str(run.dir / "c0.json"))
    c.wait(600)
    run.procs[0].send_signal(signal.SIGINT)
    run.procs[0].wait(10)
    cj = run.load("c0.json")
    us = [x / 1e3 for x in cj["rtts"]]
    _ = t0
    return {"rtt_us": pct(us, 50, 90, 99, 99.9), "batch_cmds": 8,
            "client_cpu_us_per_rtt": round(cj["cpu_s"] / len(us) * 1e6, 2), "hello_ms": round(cj["hello_ms"], 3)}


def bench_load(root: Path, transport: str, n_clients: int, seconds: float, work_ms: float,
               rate: float, staller: str | None = None, stall_at: float = 4.0) -> dict:
    tag = f"{transport}-load{n_clients}" + (f"-{staller}" if staller else "")
    run = Run(root, tag)
    t0 = start_engine(run, transport, "ipc", 60, seconds + 1.0, work_ms)
    clients = []
    for i in range(n_clients):
        args = ["client", "--disc", str(run.disc), "--mode", "load", "--rate", str(rate),
                "--t0-ns", str(t0), "--seconds", str(seconds), "--out", str(run.dir / f"c{i}.json")]
        if staller == "app" and i == n_clients - 1:
            args += ["--stall-at", str(stall_at)]
        clients.append(run.py(*args))
    resume_at = seconds - RESUME_BEFORE_END
    if staller == "sigstop":
        victim = clients[-1]
        time.sleep(max(0.0, (t0 - time.monotonic_ns()) / 1e9 + stall_at))
        victim.send_signal(signal.SIGSTOP)
        time.sleep(max(0.0, (t0 - time.monotonic_ns()) / 1e9 + resume_at))
        victim.send_signal(signal.SIGCONT)
    run.finish()
    e = run.load("engine.json")
    cs = [run.load(f"c{i}.json") for i in range(n_clients)]
    s = lambda x: t0 + int(x * 1e9)
    out: dict = {"clients": n_clients, "batch_rate_hz": rate, "seconds": seconds, "work_ms": work_ms,
                 "engine_cpu_process_s": round(e["cpu_process_s"], 3),
                 "engine_cpu_frame_thread_s": round(e["cpu_frame_thread_s"], 3),
                 "engine_server": e["server"], "gil": e["gil"]}
    out["engine_cpu_off_frame_pct"] = round(100 * (e["cpu_process_s"] - e["cpu_frame_thread_s"]) / seconds, 2)
    if staller:
        out["before"] = engine_window(e, s(1.5), s(stall_at))
        out["memory_before"] = mem_summary(e, s(1.5), s(stall_at))
        healthy = cs[:-1]
        out["healthy_feed_before"] = [feed_window(c, s(1.5), s(stall_at)) for c in healthy]
        out["healthy_rtt_ms_during"] = [pct([r / 1e6 for r in c["rtts"]], 50, 99) for c in healthy]
        if staller == "app":
            out["staller_events"] = event_summary(cs[-1])
            stall_end = seconds
        else:
            stall_end = resume_at
            out["stopped_s"] = round(resume_at - stall_at, 1)
            out["after_resume"] = resumed_feed(cs[-1], s(resume_at), s(seconds))
        out["during"] = engine_window(e, s(stall_at + 1), s(stall_end))
        out["memory_during"] = mem_summary(e, s(stall_at + 1), s(stall_end))
        out["healthy_feed_during"] = [feed_window(c, s(stall_at + 1), s(stall_end)) for c in healthy]
    else:
        out["engine"] = engine_window(e, s(1.5), s(seconds))
        out["memory"] = mem_summary(e, s(1.5), s(seconds))
        out["feed"] = [feed_window(c, s(1.5), s(seconds)) for c in cs]
        out["events"] = [event_summary(c) for c in cs]
        out["rtt_ms_at_60hz"] = [pct([r / 1e6 for r in c["rtts"]], 50, 99) for c in cs]
        out["client_rss_mb"] = [round(c["rss"] / 2**20, 1) for c in cs]
        out["client_threads"] = [c["threads"] for c in cs]
        out["client_cpu_pct"] = [round(100 * c["cpu_s"] / seconds, 2) for c in cs]
    return out


def bench_auth(root: Path, transport: str) -> dict:
    run = Run(root, f"{transport}-auth")
    start_engine(run, transport, "ipc", 60, 6, 0, lead_s=0)
    c = run.py("client", "--disc", str(run.disc), "--mode", "auth", "--out", str(run.dir / "c0.json"))
    c.wait(30)
    run.finish()
    return run.load("c0.json")


# --- C++ ----------------------------------------------------------------------

def build_cpp(build: Path) -> dict:
    cmake = shutil.which("cmake")
    if not cmake:
        return {"built": False, "why": "cmake not found"}
    build.mkdir(parents=True, exist_ok=True)
    t = time.monotonic()
    cfg = subprocess.run([cmake, "-S", str(HERE / "cpp"), "-B", str(build), "-DCMAKE_BUILD_TYPE=Release"],
                         capture_output=True, text=True, check=False)
    if cfg.returncode:
        return {"built": False, "why": "cmake configure failed", "log": cfg.stdout[-1500:] + cfg.stderr[-1500:]}
    out = {}
    for target in ("zmq_client", "grpc_client"):
        t1 = time.monotonic()
        b = subprocess.run([cmake, "--build", str(build), "--target", target, "-j", "4"],
                           capture_output=True, text=True, check=False)
        exe = build / target
        out[target] = ({"built": True, "build_s": round(time.monotonic() - t1, 1),
                        "binary_kb": exe.stat().st_size // 1024} if b.returncode == 0 and exe.exists()
                       else {"built": False, "why": "build failed", "log": (b.stdout + b.stderr)[-2000:]})
    out["configure_s"] = round(time.monotonic() - t - sum(v.get("build_s", 0) for v in out.values()
                                                         if isinstance(v, dict)), 1)
    return out


def bench_cpp(root: Path, build: Path, transport: str, n: int) -> dict:
    exe = build / f"{transport}_client"
    if not exe.exists():
        return {"ran": False}
    res = {}
    for hz, label in ((0, "echo"), (60, "at_60hz")):
        run = Run(root, f"cpp-{transport}-{label}")
        start_engine(run, transport, "ipc", hz, 60 if hz == 0 else 8, 0, lead_s=0)
        p = subprocess.run([str(exe), str(run.disc), str(n if hz == 0 else 50), "0" if hz == 0 else "3"],
                           capture_output=True, text=True, timeout=300, check=False)
        run.procs[0].send_signal(signal.SIGINT)
        run.procs[0].wait(15)
        try:
            res[label] = json.loads(p.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            res[label] = {"error": (p.stdout + p.stderr)[-1500:]}
    return res


def loc(path: Path) -> int:
    n = 0
    for line in path.read_text().splitlines():
        s = line.strip()
        if s and not s.startswith(("#", "//", "*", "/*", '"""')):
            n += 1
    return n


def class_loc(path: Path, name: str) -> int:
    """Lines of code in one class, without its docstring, comments or blank lines."""
    import ast
    src = path.read_text()
    node = next(n for n in ast.parse(src).body if isinstance(n, ast.ClassDef) and n.name == name)
    lines = src.splitlines()[node.lineno - 1:node.end_lineno]
    doc = ast.get_docstring(node)
    body = "\n".join(lines)
    if doc:
        body = body.replace(doc, "", 1)
    return sum(1 for ln in body.splitlines() if ln.strip() and not ln.strip().startswith(("#", '"""')))


def cmd_bench(a) -> None:
    import grpc
    import psutil
    import zmq
    # A short base: a Unix socket's path is limited to 104 bytes on macOS.
    root = Path(tempfile.mkdtemp(prefix="hs-spike-", dir="/tmp" if Path("/tmp").is_dir() else None))
    os.chmod(root, 0o700)
    quick = a.quick
    secs = 6 if quick else 10
    n_echo = 3000 if quick else 20000
    result: dict = {
        "machine": {"platform": platform.platform(), "machine": platform.machine(),
                    "cpus": os.cpu_count(), "python": sys.version.split()[0],
                    "mem_gb": round(psutil.virtual_memory().total / 2**30, 1)},
        "versions": {"pyzmq": zmq.__version__, "libzmq": zmq.zmq_version(), "grpcio": grpc.__version__},
        "settings": {"work_ms": a.work_ms, "feed_ids": 200, "batch_cmds": 8, "batch_rate_hz": a.rate,
                     "load_seconds": secs, "echo_batches": n_echo, "codec": "json"},
    }
    for transport in ("zmq", "grpc"):
        r: dict = {}
        print(f"== {transport}", file=sys.stderr)
        r["auth"] = bench_auth(root, transport)
        r["echo_ipc"] = bench_echo(root, transport, "ipc", n_echo)
        r["echo_tcp"] = bench_echo(root, transport, "tcp", n_echo)
        print(f"   echo ipc {r['echo_ipc']['rtt_us']}", file=sys.stderr)
        for n in (0, 1, 2, 4):
            r[f"load_{n}"] = bench_load(root, transport, n, secs, a.work_ms, a.rate)
            print(f"   load {n}: boundary {r[f'load_{n}']['engine'].get('boundary_ms')}", file=sys.stderr)
        for staller in ("app", "sigstop"):
            r[f"stall_{staller}"] = bench_load(root, transport, 3, secs + 4, a.work_ms, a.rate, staller)
            print(f"   stall {staller}: during {r[f'stall_{staller}']['during'].get('boundary_ms')}",
                  file=sys.stderr)
        result[transport] = r
    result["python_client_loc"] = {"zmq": class_loc(HERE / "zmq_side.py", "ZmqClient"),
                                   "grpc": class_loc(HERE / "grpc_side.py", "GrpcClient"),
                                   "grpc_proto": loc(HERE / "control.proto")}
    if a.cpp:
        build = root / "cpp-build"
        result["cpp_build"] = build_cpp(build)
        result["cpp_loc"] = {t: loc(HERE / "cpp" / f"{t}_client.cpp") for t in ("zmq", "grpc")}
        for transport in ("zmq", "grpc"):
            result.setdefault("cpp", {})[transport] = bench_cpp(root, build, transport, 5000 if quick else 20000)
    Path(a.out).write_text(json.dumps(result, indent=1) + "\n")
    print(f"wrote {a.out}", file=sys.stderr)
    if not a.keep:
        shutil.rmtree(root, ignore_errors=True)


def _num(x: float) -> str:
    return f"{x:.0f}" if abs(x) >= 100 else f"{x:.1f}" if abs(x) >= 10 else f"{x:.2f}"


def _p(d: dict, *keys: str) -> str:
    return " / ".join(_num(d[k]) if k in d else "-" for k in keys)


def cmd_table(a) -> None:
    """Print the summary's headline numbers as Markdown tables."""
    d = json.loads(Path(a.result).read_text())
    m = d["machine"]
    print(f"{m['platform']}, {m['cpus']} CPUs, Python {m['python']}; "
          f"pyzmq {d['versions']['pyzmq']} (libzmq {d['versions']['libzmq']}), grpcio {d['versions']['grpcio']}\n")
    print("| Round trip of a batch, µs (p50 / p99 / p99.9) | ZeroMQ | gRPC |\n|---|---|---|")
    for key, label in (("echo_ipc", "Python client, Unix socket"), ("echo_tcp", "Python client, TCP loopback")):
        print(f"| {label} | {_p(d['zmq'][key]['rtt_us'], 'p50', 'p99', 'p99.9')} "
              f"| {_p(d['grpc'][key]['rtt_us'], 'p50', 'p99', 'p99.9')} |")
    if "cpp" in d:
        print("| C++ client, Unix socket | " + " | ".join(
            _p(d["cpp"][t].get("echo", {}).get("rtt_us", {}), "p50", "p99", "p99.9") for t in ("zmq", "grpc")) + " |")
    print("| Python client against the 60 Hz frame, ms (p50 / p99) | " + " | ".join(
        _p(d[t]["load_1"]["rtt_ms_at_60hz"][0], "p50", "p99") for t in ("zmq", "grpc")) + " |")
    print("\n| Clients | ZeroMQ: frame-thread ms p50 / p99 / p99.9 | gRPC: frame-thread ms | "
          "ZeroMQ: CPU off the frame thread, % of a core | gRPC: off the frame thread | ZeroMQ: threads, RSS MB "
          "| gRPC: threads, RSS MB |\n|---|---|---|---|---|---|---|")
    for n in (0, 1, 2, 4):
        z, g = d["zmq"][f"load_{n}"], d["grpc"][f"load_{n}"]
        print(f"| {n} | {_p(z['engine']['boundary_ms'], 'p50', 'p99', 'p99.9')} "
              f"| {_p(g['engine']['boundary_ms'], 'p50', 'p99', 'p99.9')} "
              f"| {z['engine_cpu_off_frame_pct']} | {g['engine_cpu_off_frame_pct']} "
              f"| {z['memory']['threads']}, {z['memory']['rss_mb_last']} | {g['memory']['threads']}, {g['memory']['rss_mb_last']} |")
    print("\n| Feed of 200 ids at 60 Hz, 4 clients | ZeroMQ | gRPC |\n|---|---|---|")
    for key, label, ks in (("latency_ms", "send to read, ms (p50 / p99 / p99.9)", ("p50", "p99", "p99.9")),
                           ("interval_ms", "interval between reads, ms (p1 / p50 / p99)", ("p1", "p50", "p99"))):
        print(f"| {label} | " + " | ".join(_p(d[t]["load_4"]["feed"][0][key], *ks) for t in ("zmq", "grpc")) + " |")
    print("| frames skipped, all clients | " + " | ".join(
        str(sum(f["skipped_frames"] for f in d[t]["load_4"]["feed"])) for t in ("zmq", "grpc")) + " |")
    print("| client: threads, RSS MB, CPU % | " + " | ".join(
        f"{d[t]['load_4']['client_threads'][0]}, {d[t]['load_4']['client_rss_mb'][0]}, {d[t]['load_4']['client_cpu_pct'][0]}"
        for t in ("zmq", "grpc")) + " |")
    print("\n| One of three clients stalls | ZeroMQ | gRPC |\n|---|---|---|")
    for st, label in (("stall_app", "stops reading"), ("stall_sigstop", "is stopped (SIGSTOP)")):
        z, g = d["zmq"][st], d["grpc"][st]
        print(f"| {label}: frame-thread ms p99, before → during | {z['before']['boundary_ms']['p99']:.2f} → "
              f"{z['during']['boundary_ms']['p99']:.2f} | {g['before']['boundary_ms']['p99']:.2f} → "
              f"{g['during']['boundary_ms']['p99']:.2f} |")
        print(f"| {label}: other clients' feed latency p99 ms, before → during | " + " | ".join(
            f"{d[t][st]['healthy_feed_before'][0]['latency_ms']['p99']:.2f} → "
            f"{d[t][st]['healthy_feed_during'][0]['latency_ms']['p99']:.2f}" for t in ("zmq", "grpc")) + " |")
        print(f"| {label}: engine RSS MB, before → end of stall | " + " | ".join(
            f"{d[t][st]['memory_before']['rss_mb_last']} → {d[t][st]['memory_during']['rss_mb_last']}"
            for t in ("zmq", "grpc")) + " |")
    print("| resumed after SIGSTOP: stale feeds read before the newest, ms until fresh | " + " | ".join(
        f"{d[t]['stall_sigstop']['after_resume']['stale_feeds_read_first']}, "
        f"{d[t]['stall_sigstop']['after_resume']['ms_until_fresh']}" for t in ("zmq", "grpc")) + " |")
    if "cpp_build" in d:
        b = d["cpp_build"]
        print("\n| C++ client | ZeroMQ (cppzmq) | gRPC (grpc++) |\n|---|---|---|")
        print("| built | " + " | ".join(str(b.get(f"{t}_client", {}).get("built")) for t in ("zmq", "grpc")) + " |")
        print("| lines (no comments) | " + " | ".join(str(d["cpp_loc"][t]) for t in ("zmq", "grpc")) + " |")
        print("| build s, binary KB | " + " | ".join(
            f"{b.get(f'{t}_client', {}).get('build_s')}, {b.get(f'{t}_client', {}).get('binary_kb')}"
            for t in ("zmq", "grpc")) + " |")
        print("| feed at 60 Hz: reads, skipped | " + " | ".join(
            f"{d['cpp'][t].get('at_60hz', {}).get('feed', {}).get('feeds')}, "
            f"{d['cpp'][t].get('at_60hz', {}).get('feed', {}).get('skipped_frames')}" for t in ("zmq", "grpc")) + " |")
        print("| wrong token refused | " + " | ".join(
            str(d["cpp"][t].get("echo", {}).get("bad_token")) for t in ("zmq", "grpc")) + " |")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bench")
    b.add_argument("--out", required=True)
    b.add_argument("--cpp", action="store_true")
    b.add_argument("--quick", action="store_true")
    b.add_argument("--keep", action="store_true", help="keep the raw per-process files")
    b.add_argument("--work-ms", type=float, default=6.0, help="pure-Python work per frame")
    b.add_argument("--rate", type=float, default=30.0, help="batches a second per client")
    b.add_argument("--venv", type=Path, default=DEFAULT_VENV)
    t = sub.add_parser("table")
    t.add_argument("result")
    e = sub.add_parser("engine")
    e.add_argument("--transport", choices=("zmq", "grpc"), required=True)
    e.add_argument("--kind", choices=("ipc", "tcp"), default="ipc")
    e.add_argument("--disc", required=True)
    e.add_argument("--hz", type=float, default=60.0)
    e.add_argument("--t0-ns", type=int, default=0)
    e.add_argument("--seconds", type=float, default=10.0)
    e.add_argument("--work-ms", type=float, default=6.0)
    e.add_argument("--out", required=True)
    c = sub.add_parser("client")
    c.add_argument("--disc", required=True)
    c.add_argument("--mode", choices=("load", "echo", "auth"), default="load")
    c.add_argument("--n", type=int, default=10000)
    c.add_argument("--cmds", type=int, default=8)
    c.add_argument("--rate", type=float, default=30.0)
    c.add_argument("--t0-ns", type=int, default=0)
    c.add_argument("--seconds", type=float, default=10.0)
    c.add_argument("--stall-at", type=float, default=None)
    c.add_argument("--out", required=True)
    a = p.parse_args()
    if a.cmd == "table":
        return cmd_table(a)
    if not _have_deps():
        if a.cmd != "bench":
            sys.exit("pyzmq, grpcio, grpcio-tools and psutil are needed: run `bench` once to install them")
        _bootstrap(a.venv)
    if a.cmd == "engine" and a.t0_ns == 0:
        a.t0_ns = time.monotonic_ns()
    {"bench": cmd_bench, "engine": cmd_engine, "client": cmd_client}[a.cmd](a)


if __name__ == "__main__":
    main()
