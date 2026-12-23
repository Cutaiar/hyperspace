//! A ROUTER that answers reads from the newest published snapshot on a thread of its own:
//! `hyperspace.control/1`'s envelope (one JSON object a message, ``op`` and ``ask``), only
//! the ops a timing client needs. It takes no lock Python or the render thread holds.

use serde_json::{json, value::RawValue, Value};
use std::collections::HashMap;
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering::Relaxed};
use std::sync::Arc;

use crate::triple::Triple;

/// The frame it was made at, and each published read's answer as JSON, by name.
pub type Snapshot = (u64, HashMap<String, Box<RawValue>>);

#[derive(serde::Serialize)]
struct Answer<'a> {
    v: &'a RawValue,
}

pub fn serve(addr: String, snap: Arc<Triple<Vec<u8>>>, stop: Arc<AtomicBool>, served: Arc<AtomicU64>) {
    let ctx = zmq::Context::new();
    let sock = ctx.socket(zmq::ROUTER).unwrap();
    sock.set_linger(0).unwrap();
    sock.set_rcvtimeo(50).unwrap();
    sock.bind(&addr).unwrap();
    while !stop.load(Relaxed) {
        let Ok(parts) = sock.recv_multipart(0) else { continue };
        let [ident, data] = &parts[..] else { continue };
        let Ok(msg) = serde_json::from_slice::<Value>(data) else { continue };
        let ask = &msg["ask"];
        let out = match msg["op"].as_str() {
            Some("ping") => json!({"op": "pong", "ask": ask}).to_string(),
            Some("read") => read(ask, &msg["reads"], snap.read()),
            _ => json!({"op": "refused", "ask": ask}).to_string(),
        };
        // a peer that is full or gone is never waited on
        let _ = sock.send_multipart([ident.as_slice(), out.as_bytes()], zmq::DONTWAIT);
        served.fetch_add(1, Relaxed);
    }
}

fn read(ask: &Value, reads: &Value, blob: &[u8]) -> String {
    let (at, held): Snapshot = serde_json::from_slice(blob).unwrap_or_default();
    let mut out = format!("{{\"op\":\"read\",\"ask\":{ask},\"at\":{at},\"reads\":[");
    for (i, one) in reads.as_array().into_iter().flatten().enumerate() {
        if i > 0 {
            out.push(',');
        }
        match one[0].as_str().and_then(|n| held.get(n)) {
            Some(v) => out.push_str(&serde_json::to_string(&Answer { v }).unwrap()),
            None => out.push_str("{\"r\":\"not published\"}"),
        }
    }
    out.push_str("]}");
    out
}
