"""Run the engine under a stack sampler that needs no GIL, plus frame-time and GC pause records."""
import faulthandler, gc, glfw, json, os, sys, threading, time
OUT = os.environ["HT_OUT"]
frames, gcs = [], []
last = [None]
orig_poll = glfw.poll_events
def poll():
    now = time.perf_counter()
    if last[0] is not None and armed.is_set():
        frames.append(round((now - last[0]) * 1000, 2))
    last[0] = now
    if armed.is_set():
        faulthandler.cancel_dump_traceback_later()
        faulthandler.dump_traceback_later(0.06, file=dump_file[0])
    return orig_poll()
glfw.poll_events = poll
armed = threading.Event()
dump_file = [None]
t0 = [0.0]
def gccb(phase, info):
    if phase == "start":
        t0[0] = time.perf_counter()
    elif armed.is_set():
        gcs.append((info["generation"], round((time.perf_counter() - t0[0]) * 1000, 2)))
gc.callbacks.append(gccb)
def control():
    while not os.path.exists(OUT + ".go"):
        time.sleep(0.2)
    dump = open(OUT + ".stacks", "wb", buffering=0)
    dump_file[0] = dump
    armed.set()
    while not os.path.exists(OUT + ".stop"):
        time.sleep(0.2)
    faulthandler.cancel_dump_traceback_later()
    armed.clear()
    dump.flush()
    json.dump({"frames_ms": frames, "gc": gcs}, open(OUT + ".json", "w"))
threading.Thread(target=control, daemon=True).start()
sys.argv = ["hyperspace", "--engine", "--panel", "here"]
from hyperspace.app import run
run()
