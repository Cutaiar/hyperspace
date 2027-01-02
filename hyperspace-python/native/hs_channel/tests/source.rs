//! A source and an engine's intake over TCP, through a wire that can be cut: ZeroMQ connects
//! again by itself and loses what was on its way, and nothing said may be lost with it.

use std::io::{Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use hs_channel::intake::Intake;
use hs_channel::link::Limits;
use hs_channel::port::{Kind, Port};
use hs_channel::signals::{Got, Heard, GONE};
use hs_channel::source::Source;

const LIMITS: Limits = Limits {
    event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
    most_request: 1 << 20, most_fed: 1 << 16,
};
const LONG: Duration = Duration::from_secs(15);

fn open(at: &str) -> Intake {
    let any = "tcp://127.0.0.1:*";
    let intake = Intake::open([at, any, any, any], &LIMITS).unwrap();
    intake.admit(vec!["other".into(), "secret".into()]);
    intake
}

/// Passes bytes on to `to`, until it is cut.
struct Wire {
    at: String,
    live: Arc<Mutex<Vec<TcpStream>>>,
    down: Arc<AtomicBool>,
}

impl Wire {
    fn new(to: &str) -> Wire {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let at = format!("tcp://{}", listener.local_addr().unwrap());
        let (live, down) = (Arc::new(Mutex::new(vec![])), Arc::new(AtomicBool::new(false)));
        let (to, kept, is_down) = (to.trim_start_matches("tcp://").to_string(), live.clone(), down.clone());
        std::thread::spawn(move || {
            for near in listener.incoming().map_while(Result::ok) {
                let Ok(far) = TcpStream::connect(&to) else { continue };
                if is_down.load(Ordering::SeqCst) {
                    continue;
                }
                kept.lock().unwrap().extend([near.try_clone().unwrap(), far.try_clone().unwrap()]);
                for (mut from, mut to) in [(near.try_clone().unwrap(), far.try_clone().unwrap()), (far, near)] {
                    std::thread::spawn(move || {
                        let mut some = [0; 512];
                        while let Ok(n @ 1..) = from.read(&mut some) {
                            if to.write_all(&some[..n]).is_err() {
                                break;
                            }
                        }
                        let _ = (from.shutdown(Shutdown::Both), to.shutdown(Shutdown::Both));
                    });
                }
            }
        });
        Wire { at, live, down }
    }

    fn cut(&self) {
        for s in self.live.lock().unwrap().drain(..) {
            let _ = s.shutdown(Shutdown::Both);
        }
    }
}

fn until(mut done: impl FnMut() -> bool) {
    let end = Instant::now() + LONG;
    while !done() {
        assert!(Instant::now() < end, "it never came");
        std::thread::sleep(Duration::from_millis(1));
    }
}

fn heard(intake: &Intake, all: &mut Vec<Got>) {
    let taken = intake.take(9, 9).unwrap().heard;
    assert!(taken.len() <= 1, "one source, whatever its link did");
    all.extend(taken.into_iter().flat_map(|(_, got)| got));
}

#[test]
fn a_wire_cut_again_and_again_loses_no_message_and_no_step() {
    let intake = open("tcp://127.0.0.1:*");
    let wire = Wire::new(&intake.at[0]);
    let source = Source::connect(&wire.at, "desk", "secret").unwrap();
    let (wheel, say) = (source.port(Port::new("wheel", Kind::Total(1))), source.port(Port::new("say", Kind::Message)));
    let (mut all, mut sent, start) = (vec![], 0u32, Instant::now());
    let mut cuts = 0;
    while start.elapsed() < Duration::from_secs(4) {
        source.add(wheel, &[1]).unwrap();
        source.say(say, sent.to_le_bytes().to_vec()).unwrap();
        sent += 1;
        if start.elapsed().as_millis() / 170 > cuts {
            cuts += 1;
            wire.cut();
        }
        heard(&intake, &mut all);
        std::thread::sleep(Duration::from_millis(1));
    }
    let messages = |all: &[Got]| all.iter().filter_map(|g| match &g.heard {
        Heard::Message(b) => Some(u32::from_le_bytes(b[..].try_into().unwrap())),
        _ => None,
    }).collect::<Vec<_>>();
    until(|| {
        heard(&intake, &mut all);
        messages(&all).last() == Some(&(sent - 1))
    });
    assert!(messages(&all).into_iter().eq(0..sent), "each once, in order, {sent} over {cuts} cuts");
    let steps: i32 = all.iter().filter_map(|g| if let Heard::Moved(by) = &g.heard { Some(by[0]) } else { None }).sum();
    assert_eq!(steps, sent as i32);
}

#[test]
fn a_button_held_is_let_go_while_the_wire_is_down_and_a_press_made_then_lands_after() {
    let intake = open("tcp://127.0.0.1:*");
    let wire = Wire::new(&intake.at[0]);
    let source = Source::connect(&wire.at, "pad", "secret").unwrap();
    let (fine, pad) = (source.port(Port::new("fine", Kind::Event)), source.port(Port::new("pad", Kind::Event)));
    source.down(fine, 1.0).unwrap();
    let mut all = vec![];
    until(|| { heard(&intake, &mut all); all.len() == 1 });
    wire.down.store(true, Ordering::SeqCst);
    wire.cut();
    let cut = Instant::now();
    source.down(pad, 0.5).unwrap();
    source.up(pad).unwrap();
    until(|| { heard(&intake, &mut all); all.len() == 2 });
    assert!(cut.elapsed().as_micros() as u64 >= GONE - 300_000);
    wire.down.store(false, Ordering::SeqCst);
    until(|| { heard(&intake, &mut all); all.len() == 5 });
    let said: Vec<Heard> = all.into_iter().map(|g| g.heard).collect();
    assert_eq!(said, [Heard::Down(1.0), Heard::Up, Heard::Held(1.0), Heard::Down(0.5), Heard::Up]);
}

#[test]
fn a_source_that_closes_is_gone_at_once_with_all_it_said() {
    let intake = open("tcp://127.0.0.1:*");
    let mut all = vec![];
    for n in 0..20u32 {
        let source = Source::connect(&intake.at[0], "pad", "secret").unwrap();
        let (pad, say) = (source.port(Port::new("pad", Kind::Event)), source.port(Port::new("say", Kind::Message)));
        until(|| source.answered());
        source.down(pad, 1.0).unwrap();
        source.say(say, n.to_le_bytes().to_vec()).unwrap();
        let closing = Instant::now();
        drop(source);
        until(|| { heard(&intake, &mut all); all.len() == 3 });
        assert!(closing.elapsed().as_micros() as u64 <= GONE / 4, "{:?}", closing.elapsed());
        let said: Vec<Heard> = all.drain(..).map(|g| g.heard).collect();
        assert_eq!(said, [Heard::Down(1.0), Heard::Message(n.to_le_bytes().into()), Heard::Up]);
    }
}

#[test]
fn a_source_closes_soon_whatever_became_of_its_engine() {
    let intake = open("tcp://127.0.0.1:*");
    let wire = Wire::new(&intake.at[0]);
    let source = Source::connect(&wire.at, "pad", "secret").unwrap();
    until(|| source.answered());
    wire.down.store(true, Ordering::SeqCst);
    wire.cut();
    let closing = Instant::now();
    drop(source);
    assert!(closing.elapsed() < Duration::from_millis(500), "{:?}", closing.elapsed());
}

#[test]
fn an_engine_that_starts_again_is_found_and_told_where_things_stand() {
    let first = open("tcp://127.0.0.1:*");
    let at = first.at[0].clone();
    let source = Source::connect(&at, "desk", "secret").unwrap();
    let knob = source.port(Port::new("knob", Kind::Value(1)));
    source.set(knob, &[0.25]).unwrap();
    let mut all = vec![];
    until(|| { heard(&first, &mut all); all.len() == 1 });
    std::thread::sleep(Duration::from_millis(600));      // acknowledged
    drop(first);
    let second = open(&at);
    let mut all = vec![];
    until(|| { heard(&second, &mut all); all.len() == 1 });
    assert_eq!(all[0].heard, Heard::Value { value: [0.25].into(), standing: true });
}

#[test]
fn a_source_without_the_token_is_not_let_in_and_a_request_beside_one_is_left_as_it_is() {
    let intake = open("tcp://127.0.0.1:*");
    let stranger = Source::connect(&intake.at[0], "stranger", "guess").unwrap();
    let knob = stranger.port(Port::new("knob", Kind::Value(1)));
    stranger.set(knob, &[1.0]).unwrap();
    let ctx = zmq::Context::new();
    let client = ctx.socket(zmq::DEALER).unwrap();
    client.connect(&intake.at[0]).unwrap();
    client.send("{\"op\": \"hello\"}", 0).unwrap();
    std::thread::sleep(Duration::from_millis(700));
    let taken = intake.take(9, 9).unwrap();
    assert_eq!((taken.requests.len(), taken.heard.len(), stranger.answered()), (1, 0, false));
    assert_eq!(taken.requests[0].1, b"{\"op\": \"hello\"}");

    let source = Source::connect(&intake.at[0], "desk", "secret").unwrap();
    source.port(Port::new("knob", Kind::Value(1)));
    until(|| source.answered());
}

#[test]
fn a_frame_that_is_late_finds_the_knob_once_and_each_press() {
    let intake = open("tcp://127.0.0.1:*");
    let source = Source::connect(&intake.at[0], "desk", "secret").unwrap();
    let (knob, pad) = (source.port(Port::new("knob", Kind::Value(1))), source.port(Port::new("pad", Kind::Event)));
    until(|| source.answered());
    for i in 0..500 {
        source.set(knob, &[i as f32]).unwrap();
        if i == 250 {
            source.down(pad, 1.0).unwrap();
        }
        std::thread::sleep(Duration::from_micros(200));
    }
    std::thread::sleep(Duration::from_millis(100));
    let mut all = vec![];
    heard(&intake, &mut all);
    let said: Vec<Heard> = all.into_iter().map(|g| g.heard).collect();
    let at = |v: f32| Heard::Value { value: [v].into(), standing: false };
    assert_eq!(said, [at(250.0), Heard::Down(1.0), at(499.0)]);
    let ports = intake.take(0, 0).unwrap();
    assert!(ports.heard.is_empty());
}
