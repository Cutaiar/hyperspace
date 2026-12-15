// The bridge's page: says hello, reads the snapshot, follows the events and
// the fast feed over the WebSocket, shows a handful of params and sets them.
"use strict";

const SHOWN = 8;                       // params shown at once
const $ = (sel) => document.querySelector(sel);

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
    method: "POST", credentials: "same-origin",
    headers: {"Content-Type": "application/json"}, body: JSON.stringify(msg),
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
    const got = await post(`/s/${session}`, {op: "snapshot"});
    const r = refused(got);
    if (r) { say(r.words); return; }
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
  if (stale) { held.push(e); return; }
  if (e.run === run && e.seq <= seq) return;          // the snapshot holds it
  if (e.run !== run || e.seq !== seq + 1) { held = [e]; read(); return; }
  seq = e.seq;
  log(`${e.seq} ${e.kind}${e.by ? " by " + e.by : ""}${e.ids ? ": " + e.ids.join(", ") : ""}`);
  if (["graph", "table", "patch", "params"].includes(e.kind)) read();
}

async function set(id, norm) {
  if (sending.has(id)) { sending.set(id, norm); return; }   // the newest goes once the last lands
  sending.set(id, norm);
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
}

function follow() {
  const ws = new WebSocket(`ws://${location.host}/s/${session}/events`);
  ws.onmessage = (m) => {
    const doc = JSON.parse(m.data);
    if (doc.kind === undefined) feed(doc.ids); else event(doc);
  };
  ws.onclose = () => say("the bridge has closed this page's session; reload to begin another");
}

async function start() {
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
      method: "POST", keepalive: true, credentials: "same-origin",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify({op: "bye"}),
    });
  });
}

start().catch((e) => say(String(e)));
