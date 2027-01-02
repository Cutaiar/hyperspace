//! The engine's end over real sockets: what comes is taken from each client in turn, what waits
//! is bounded, a feed is its newest to whoever joins, and a client gone is said.

use std::time::{Duration, Instant};

use hs_channel::intake::{Intake, Taken};
use hs_channel::link::Limits;
use zmq::{Context, Socket, SocketType, DONTWAIT};

const LIMITS: Limits = Limits {
    event_hwm: 1000, feed_hwm: 4, fed_hwm: 16, heartbeat_ms: 1000, heartbeat_timeout_ms: 5000,
    most_request: 1 << 20, most_fed: 1 << 16,
};
const LONG: Duration = Duration::from_secs(10);

fn open() -> Intake {
    Intake::open(["tcp://127.0.0.1:*"; 4], &LIMITS).unwrap()
}

fn client(ctx: &Context, kind: SocketType, at: &str, who: &str) -> Socket {
    let s = ctx.socket(kind).unwrap();
    s.set_linger(0).unwrap();
    s.set_rcvtimeo(LONG.as_millis() as i32).unwrap();
    if kind == SocketType::DEALER {
        s.set_identity(who.as_bytes()).unwrap();
    }
    s.connect(at).unwrap();
    s
}

fn until(mut done: impl FnMut() -> bool) {
    let end = Instant::now() + LONG;
    while !done() {
        assert!(Instant::now() < end, "it never came");
        std::thread::sleep(Duration::from_millis(1));
    }
}

fn whose(taken: &Taken) -> Vec<&str> {
    taken.requests.iter().map(|(who, _)| std::str::from_utf8(who).unwrap()).collect()
}

#[test]
fn a_client_that_floods_is_taken_in_turn_and_waits_in_its_own_queue() {
    let (ctx, intake) = (Context::new(), open());
    let flood = client(&ctx, SocketType::DEALER, &intake.at[0], "flood");
    let sent = (0..5000).take_while(|i: &i32| flood.send(&format!("{{{i}}}"), DONTWAIT).is_ok()).count();
    until(|| intake.waiting().0 >= 256);
    let other = client(&ctx, SocketType::DEALER, &intake.at[0], "other");
    other.send("a", 0).unwrap();
    other.send("b", 0).unwrap();
    std::thread::sleep(Duration::from_millis(100));
    assert!(intake.waiting().0 <= 256 + 2, "{} wait", intake.waiting().0);

    let (mut from_flood, mut frames, mut heard) = (vec![], 0, vec![]);
    while from_flood.len() < sent {
        let taken = intake.take(64, 0).unwrap();
        assert!(taken.requests.len() <= 64);
        frames += !taken.requests.is_empty() as usize;
        if whose(&taken).contains(&"other") {
            heard.push(frames);
        }
        from_flood.extend(taken.requests.iter().filter(|(w, _)| w == b"flood")
            .map(|(_, b)| std::str::from_utf8(b).unwrap().trim_matches(['{', '}']).parse::<i32>().unwrap()));
        std::thread::sleep(Duration::from_millis(1));
    }
    assert!(from_flood.iter().copied().eq(0..sent as i32), "each of them, in order");
    assert!(*heard.last().unwrap() <= 6, "the other waited {heard:?} frames");
}

#[test]
fn an_answer_reaches_its_client_and_one_gone_is_said() {
    let (ctx, intake) = (Context::new(), open());
    let here = client(&ctx, SocketType::DEALER, &intake.at[0], "here");
    here.send("hello", 0).unwrap();
    until(|| intake.waiting().0 == 1);
    assert_eq!(intake.take(9, 9).unwrap().requests, [(b"here".to_vec(), b"hello".to_vec())]);
    intake.answer(b"here", b"welcome");
    assert_eq!(here.recv_bytes(0).unwrap(), b"welcome");
    assert!(intake.reach(b"here", b"there?"));
    assert!(!intake.reach(b"nobody", b"there?"));
    intake.answer(b"nobody", b"hello?");
    let mut gone = vec![];
    until(|| {
        gone.extend(intake.take(9, 9).unwrap().gone);
        gone.len() == 2
    });
    assert_eq!((gone, intake.take(9, 9).unwrap().not_sent), (vec![b"nobody".to_vec(); 2], 2));
    drop(here);
    until(|| !intake.reach(b"here", b"there?"));
}

#[test]
fn a_feed_is_its_newest_to_whoever_joins_and_nothing_once_forgotten() {
    let (ctx, intake) = (Context::new(), open());
    intake.feed(b"mine", b"1");
    intake.feed(b"mine", b"2");
    intake.feed(b"other", b"x");
    let join = || {
        let s = client(&ctx, SocketType::SUB, &intake.at[2], "");
        s.set_subscribe(b"mine").unwrap();
        s
    };
    let first = join();
    assert_eq!(first.recv_bytes(0).unwrap(), b"mine2");
    intake.feed(b"mine", b"3");
    assert_eq!(first.recv_bytes(0).unwrap(), b"mine3");
    let second = join();                    // nothing changed, and it is told
    assert_eq!(second.recv_bytes(0).unwrap(), b"mine3");
    drop((first, second));
    intake.forget(b"mine");
    let third = join();
    third.set_rcvtimeo(200).unwrap();
    assert!(third.recv_bytes(0).is_err());
    intake.feed(b"mine", b"4");
    assert_eq!(third.recv_bytes(0).unwrap(), b"mine4");
}

#[test]
fn a_feed_a_full_queue_refused_ends_at_its_newest() {
    let (ctx, intake) = (Context::new(), open());
    let slow = ctx.socket(SocketType::SUB).unwrap();
    slow.set_rcvhwm(1).unwrap();
    slow.set_rcvtimeo(LONG.as_millis() as i32).unwrap();
    slow.connect(&intake.at[2]).unwrap();
    slow.set_subscribe(b"t").unwrap();
    intake.feed(b"t", b"first");
    assert_eq!(slow.recv_bytes(0).unwrap(), b"tfirst");
    let big = vec![b'x'; 1 << 20];
    for _ in 0..64 {                        // more than the sockets between them hold
        intake.feed(b"t", &big);
        std::thread::sleep(Duration::from_millis(2));
    }
    intake.feed(b"t", b"last");
    let mut heard = 0;
    while slow.recv_bytes(0).unwrap() != b"tlast" {
        heard += 1;
    }
    assert!((1..64).contains(&heard), "{heard} of the 64 came");
}

#[test]
fn what_is_fed_is_taken_in_order_and_what_does_not_fit_waits_with_its_sender() {
    let (ctx, intake) = (Context::new(), open());
    let s = ctx.socket(SocketType::PUSH).unwrap();
    s.set_linger(0).unwrap();
    s.connect(&intake.at[3]).unwrap();
    s.send(&0u32.to_le_bytes()[..], 0).unwrap();
    let pad = [0u8; 4096];
    let mut sent = 1u32;
    until(|| {
        while s.send([&sent.to_le_bytes()[..], &pad].concat(), DONTWAIT).is_ok() {
            sent += 1;
        }
        intake.waiting().1 == 256
    });
    let mut got = vec![];
    until(|| {
        let taken = intake.take(0, 100).unwrap();
        assert!(taken.fed.len() <= 100);
        got.extend(taken.fed.iter().map(|b| u32::from_le_bytes(b[..4].try_into().unwrap())));
        got.len() as u32 == sent
    });
    assert!(got.into_iter().eq(0..sent));
}

#[test]
fn an_address_in_use_is_said() {
    let first = open();
    let Err(why) = Intake::open([first.at[0].as_str(), "tcp://127.0.0.1:*", "tcp://127.0.0.1:*", "tcp://127.0.0.1:*"], &LIMITS)
    else { panic!("it opened") };
    assert!(why.contains("in use"), "{why}");
}
