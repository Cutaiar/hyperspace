"""The browser bridge's page, run in Node with the browser it talks to stood
in for: a read of the snapshot asked for while another is under way, or by an
event held during one, is made, never dropped."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hyperspace import browser

nodejs = pytest.importorskip("nodejs_wheel")

PAGE = Path(browser.__file__).with_name("page.js")

# A browser stood in for: an element is any object that takes what the page
# sets on it; `fetch` answers a snapshot only when the test lets it; the one
# WebSocket is `globalThis.ws`.
BROWSER = r"""
const element = () => {
  const kids = [];
  return {value: "", textContent: "", dataset: {}, style: {}, kids,
          append: (...xs) => kids.push(...xs), replaceChildren: () => { kids.length = 0; },
          addEventListener: () => {}, querySelector: () => element()};
};
const found = {};
globalThis.document = {
  querySelector: (sel) => (found[sel] = found[sel] || element()),
  createElement: () => element(), activeElement: null,
};
globalThis.CSS = {escape: (s) => s};
globalThis.location = {hash: "#token=t0k", pathname: "/", host: "127.0.0.1:1"};
globalThis.history = {replaceState: () => {}};
const stored = {};
globalThis.sessionStorage = {setItem: (k, v) => { stored[k] = v; }, getItem: (k) => stored[k] ?? null};
globalThis.addEventListener = () => {};
globalThis.ws = null;
globalThis.WebSocket = class { constructor(url, protocols) { globalThis.ws = this; this.protocols = protocols; } };
globalThis.reads = [];                     // a resolver for each snapshot asked for, in order
globalThis.fetch = async (path, opts) => {
  const msg = JSON.parse(opts.body);
  let doc;
  if (msg.op === "hello") doc = {op: "welcome", client: "browser", page: "p1"};
  else if (msg.op === "snapshot") doc = await new Promise((done) => reads.push(done));
  else if (msg.op === "subscribe") doc = {op: "subscribed", subscribed: {ids: msg.ids}};
  else doc = {op: msg.op};
  return {json: async () => doc};
};
globalThis.snapshot = (seq) => ({op: "snapshot", snapshot: {
  seq, run: "r", epoch: 1, deck: "the deck", patch: "p",
  values: {columns: ["id", "norm", "text", "writable"], rows: [["a.1.x", 0.5, "0.50", true]]}}});
globalThis.settle = () => new Promise((done) => setTimeout(done, 20));
globalThis.tell = (e) => ws.onmessage({data: JSON.stringify(e)});
"""


def _run(script: str) -> dict:
    src = BROWSER + PAGE.read_text() + "\n(async () => {\n" + script + "\n})().catch((e) => {\n" \
        "  console.log(JSON.stringify({error: String(e)})); });\n"
    out = nodejs.node(["-e", src], return_completed_process=True, capture_output=True, text=True,
                      timeout=60)
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout.strip().splitlines()[-1])
    assert "error" not in got, got
    return got


def test_an_event_held_while_the_snapshot_is_read_that_asks_for_another_gets_it():
    got = _run("""
await settle();
reads.shift()(snapshot(5));                // the first read
await settle();
tell({kind: "gap", seq: 9, run: "r"});      // a read under way...
await settle();
tell({kind: "params", seq: 6, run: "r", deck: "the deck"});   // ...and an event held meanwhile
reads.shift()(snapshot(5));                // the snapshot it reads is from before that event
await settle();
console.log(JSON.stringify({asked: reads.length}));
""")
    assert got == {"asked": 1}


def test_a_gap_said_while_the_snapshot_is_read_reads_it_again():
    got = _run("""
await settle();
reads.shift()(snapshot(5));
await settle();
tell({kind: "gap", seq: 9, run: "r"});
await settle();
tell({kind: "gap", seq: 12, run: "r"});     // more were missed while it was read
reads.shift()(snapshot(10));
await settle();
console.log(JSON.stringify({asked: reads.length}));
""")
    assert got == {"asked": 1}


def test_events_held_while_the_snapshot_is_read_follow_it_in_order():
    got = _run("""
await settle();
reads.shift()(snapshot(5));
await settle();
tell({kind: "gap", seq: 9, run: "r"});
await settle();
tell({kind: "written", seq: 10, run: "r", by: "x", ids: ["a.1.x"]});
tell({kind: "written", seq: 11, run: "r", by: "x", ids: ["a.1.x"]});
reads.shift()(snapshot(9));
await settle();
console.log(JSON.stringify({asked: reads.length, log: document.querySelector("#log").textContent}));
""")
    assert got["asked"] == 0
    assert got["log"].splitlines()[:2] == ["11 written by x: a.1.x", "10 written by x: a.1.x"]
