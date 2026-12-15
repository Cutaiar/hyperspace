// The bridge's page: says hello, reads the snapshot, follows the events and
// the fast feed over the WebSocket, shows a handful of params and sets them.
"use strict";

const SHOWN = 8;                       // params shown at once
const HELD_MAX = 5000;                 // events held while the snapshot is read; past it, read again
const RETRY_MS = 300;                  // a refused snapshot is asked for again after this long
const $ = (sel) => document.querySelector(sel);

// The bridge's token: in the address's fragment once (never sent to a server),
// then in this tab's session storage, and out of the address bar.
const token = (() => {
  const got = new URLSearchParams(location.hash.slice(1)).get("token");
  try {
    if (got) sessionStorage.setItem("hyperspace-bridge", got);
    return got || sessionStorage.getItem("hyperspace-bridge");
  } catch (e) {
    return got;
  } finally {
    if (location.hash) history.replaceState(null, "", location.pathname);
  }
})();

let session = null, client = null;
let snap = null, seq = null, run = null;
let stale = true, reading = false;
let held = [];                         // events that arrived while the snapshot was read
let rows = [];                         // the snapshot's writable number params, as objects
let shown = [];                        // the ids on the page
const sending = new Map();             // id -> a norm waiting for the batch before it

function say(words) { $("#said").textContent = words || ""; }

function log(line) {
  const el = $("#log");
  el.textContent = (line + "\n" + el.textContent).slice(0, 8000);
}

async function post(path, msg) {
  const r = await fetch(path, {
    method: "POST", credentials: "omit",
    headers: {"Content-Type": "application/json", "X-Hyperspace-Token": token || ""},
    body: JSON.stringify(msg),
  });
  return r.json();
}

function refused(got) {
  if (got.op === "refusal") return got.refusal;
  if (got.op === "reply" && !got.reply.ok) return got.reply.refusal;
  return null;
}

async function read() {
  if (reading) return;
  reading = true;
  stale = true;
  try {
    let got;
    try {
      got = await post(`/s/${session}`, {op: "snapshot"});
    } catch (e) {
      got = {op: "refusal", refusal: {code: "bridge", words: String(e)}};
    }
    const r = refused(got);
    if (r) {
      say(r.words);
      if (r.code !== "no-session") setTimeout(read, RETRY_MS);
      return;
    }
    snap = got.snapshot; seq = snap.seq; run = snap.run; stale = false;
    const cols = snap.values.columns;
    rows = snap.values.rows
      .map((row) => Object.fromEntries(cols.map((c, i) => [c, row[i]])))
      .filter((p) => p.writable && typeof p.norm === "number");
    $("#who").textContent = `${client} on ${snap.deck}: ${snap.patch}`;
    draw();
    const later = held; held = [];
    later.forEach(event);
  } finally {
    reading = false;
  }
}

function draw() {
  const want = $("#filter").value.trim();
  const picked = rows.filter((p) => !want || p.id.includes(want)).slice(0, SHOWN);
  const box = $("#params");
  box.replaceChildren();
  for (const p of picked) {
    const line = document.createElement("div");
    line.className = "param";
    line.dataset.id = p.id;
    const id = document.createElement("span");
    id.className = "id"; id.textContent = p.id; id.title = p.owner_words || p.id;
    const slider = document.createElement("input");
    slider.type = "range"; slider.min = 0; slider.max = 1; slider.step = 0.001; slider.value = p.norm;
    slider.addEventListener("input", () => set(p.id, Number(slider.value)));
    const text = document.createElement("span");
    text.className = "text"; text.textContent = p.text;
    line.append(id, slider, text);
    box.append(line);
  }
  shown = picked.map((p) => p.id);
  post(`/s/${session}`, {op: "subscribe", ids: shown}).then((got) => {
    const r = refused(got);
    if (r) say(r.words);
  });
}

function feed(ids) {
  for (const [id, v] of Object.entries(ids)) {
    const line = document.querySelector(`.param[data-id="${CSS.escape(id)}"]`);
    if (!line) continue;
    const slider = line.querySelector("input");
    if (document.activeElement !== slider && !sending.has(id)) slider.value = v.norm;
    line.querySelector(".text").textContent = v.text;
  }
}

function event(e) {
  if (e.kind === "gap") { held = []; read(); return; }
  if (stale) {
    held.push(e);
    if (held.length > HELD_MAX) held = [];        // the snapshot being read covers them
    return;
  }
  if (e.run === run && e.seq <= seq) return;          // the snapshot holds it
  if (e.run !== run || e.seq !== seq + 1) { held = [e]; read(); return; }
  seq = e.seq;
  log(`${e.seq} ${e.kind}${e.by ? " by " + e.by : ""}${e.ids ? ": " + e.ids.join(", ") : ""}`);
  if (["graph", "table", "patch", "params"].includes(e.kind)) read();
}

async function set(id, norm) {
  if (sending.has(id)) { sending.set(id, norm); return; }   // the newest goes once the last lands
  sending.set(id, norm);
  try {
    while (sending.has(id)) {
      const value = sending.get(id);
      const got = await post(`/s/${session}`, {op: "batch", batch: {
        client, label: "the browser", epoch: snap.epoch,
        commands: [{verb: "set", id, norm: value}],
      }});
      const r = refused(got);
      say(r ? r.words : "");
      if (r && r.code === "stale-epoch") read();
      if (sending.get(id) === value) sending.delete(id);
    }
  } catch (e) {
    say(String(e));
  } finally {
    sending.delete(id);
  }
}

function follow() {
  const ws = new WebSocket(`ws://${location.host}/s/${session}/events`,
                           ["hyperspace.bridge", `token.${token}`]);
  ws.onmessage = (m) => {
    const doc = JSON.parse(m.data);
    if (doc.kind === undefined) feed(doc.ids); else event(doc);
  };
  ws.onclose = () => say("the bridge has closed this page's session; reload to begin another");
}

async function start() {
  if (!token) { say("open the address the bridge printed when it started"); return; }
  const got = await post("/hello", {op: "hello", name: "browser"});
  const r = refused(got);
  if (r) { say(r.words); $("#who").textContent = "not connected"; return; }
  session = got.session; client = got.client;
  follow();
  await read();
  let typing = null;
  $("#filter").addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(draw, 200);
  });
  addEventListener("pagehide", () => {
    fetch(`/s/${session}`, {
      method: "POST", keepalive: true, credentials: "omit",
      headers: {"Content-Type": "application/json", "X-Hyperspace-Token": token || ""},
      body: JSON.stringify({op: "bye"}),
    });
  });
}

start().catch((e) => say(String(e)));
