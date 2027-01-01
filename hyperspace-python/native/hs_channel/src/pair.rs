//! Two machines made known to each other by a short code that a person reads off one and types at
//! the other. From then on each knows the other by its public key (`link::Keys`), and the code
//! is worth nothing.
//!
//! The code never crosses, nor anything it could be worked out from: both ends turn it into a key
//! by SPAKE2, which only the same code makes the same, and each signs its card (`Card`) with it.
//! So one who listens learns nothing, and one who stands between, or guesses, has one guess a
//! try. The host is the engine's end: it takes `MOST_WRONG` wrong tries and then no more. A guest
//! proves that it knows the code before the host says anything that depends on it.
//!
//! Knows nothing of sockets but `with`, which calls a host.

use std::collections::VecDeque;
use std::time::Duration;

use hmac::{Hmac, Mac};
use sha2::Sha256;
use spake2::{Ed25519Group, Identity, Password, Spake2};

use crate::link::{Call, KEY};
use crate::Whose;

pub const MOST_WRONG: u32 = 5;
pub const MOST_NAME: usize = 64;
/// Guests that have begun and not yet proved anything, at most.
const MOST_GOING: usize = 16;
const ANSWER: Duration = Duration::from_secs(5);

const HELLO: u8 = 1;            // either end's half of the key
const CARD: u8 = 2;             // an end's card, signed
const WRONG: u8 = 3;            // the codes differ
const CLOSED: u8 = 4;           // no code is shown, or none any more

/// What one machine keeps of the other.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Card {
    /// Its public key, as text.
    pub key: String,
    pub name: String,
}

fn start(code: &str, host: bool) -> (Spake2<Ed25519Group>, Vec<u8>) {
    // (spaces and dashes are how a code is read, not what it is)
    let code: String = code.chars().filter(char::is_ascii_alphanumeric).collect();
    let (password, guests, hosts) = (Password::new(code), Identity::new(b"hyperspace guest"), Identity::new(b"hyperspace host"));
    if host { Spake2::start_b(&password, &guests, &hosts) } else { Spake2::start_a(&password, &guests, &hosts) }
}

fn mac(key: &[u8], host: bool, card: &[u8]) -> Hmac<Sha256> {
    let mut mac = <Hmac<Sha256> as Mac>::new_from_slice(key).expect("a key of any length will do");
    mac.update(if host { b"host" } else { b"gues" });
    mac.update(card);
    mac
}

fn signed(key: &[u8], host: bool, card: &Card) -> Vec<u8> {
    let card = [card.key.as_bytes(), card.name.as_bytes()].concat();
    [&[CARD][..], &mac(key, host, &card).finalize().into_bytes(), &card].concat()
}

/// The card in `message`, if who signed it has the same key.
fn checked(key: &[u8], host: bool, message: &[u8]) -> Option<Card> {
    let (tag, card) = message.strip_prefix(&[CARD])?.split_first_chunk::<32>()?;
    mac(key, host, card).verify_slice(tag).ok()?;
    let (key, name) = std::str::from_utf8(card).ok()?.split_at_checked(KEY)?;
    (!name.is_empty() && name.len() <= MOST_NAME).then(|| Card { key: key.into(), name: name.into() })
}

/// The engine's end, for as long as a code is shown.
pub struct Host {
    code: String,
    me: Card,
    going: VecDeque<(Whose, Vec<u8>)>,
    pub wrong: u32,
    /// Who proved that they know the code: nobody else can any more.
    pub guest: Option<Card>,
}

impl Host {
    pub fn new(code: &str, me: Card) -> Host {
        Host { code: code.into(), me, going: VecDeque::new(), wrong: 0, guest: None }
    }

    /// The code is still good.
    pub fn open(&self) -> bool {
        self.guest.is_none() && self.wrong < MOST_WRONG
    }

    /// What to answer `whose` message with.
    pub fn hear(&mut self, whose: &[u8], message: &[u8]) -> Option<Vec<u8>> {
        if !self.open() {
            return Some(vec![CLOSED]);
        }
        let had = self.going.iter().position(|(w, _)| w == whose).and_then(|i| self.going.remove(i));
        match message.split_first()? {
            (&HELLO, theirs) => {
                let (mine, half) = start(&self.code, true);
                let key = mine.finish(theirs).ok()?;
                if self.going.len() == MOST_GOING {
                    self.going.pop_front();
                }
                self.going.push_back((whose.into(), key));
                Some([&[HELLO], &half[..]].concat())
            }
            (&CARD, _) => {
                let (_, key) = had?;
                let Some(card) = checked(&key, false, message) else {
                    self.wrong += 1;
                    return Some(vec![if self.open() { WRONG } else { CLOSED }]);
                };
                self.guest = Some(card);
                Some(signed(&key, true, &self.me))
            }
            _ => None,
        }
    }
}

/// The other machine's end.
pub struct Guest {
    mine: Spake2<Ed25519Group>,
    me: Card,
}

const NO: &str = "that is not the code it shows";
const OVER: &str = "it shows no code now: ask it for a new one";
const ODD: &str = "what answers there is not a Hyperspace that pairs";

impl Guest {
    pub fn new(code: &str, me: Card) -> (Guest, Vec<u8>) {
        let (mine, half) = start(code, false);
        (Guest { mine, me }, [&[HELLO], &half[..]].concat())
    }

    /// The host's half came: the key both have, if the codes are the same, and what to send.
    pub fn prove(self, message: &[u8]) -> Result<(Vec<u8>, Vec<u8>), &'static str> {
        let half = match message.split_first() {
            Some((&HELLO, half)) => half,
            Some((&CLOSED, _)) => return Err(OVER),
            _ => return Err(ODD),
        };
        let key = self.mine.finish(half).map_err(|_| ODD)?;
        let card = signed(&key, false, &self.me);
        Ok((key, card))
    }

    /// The host's card, which only one that knows the code can sign.
    pub fn done(key: &[u8], message: &[u8]) -> Result<Card, &'static str> {
        match message.first() {
            Some(&CLOSED) => Err(OVER),
            Some(&CARD) => checked(key, true, message).ok_or(NO),
            _ => Err(NO),
        }
    }
}

/// Pair with the host at `address`, which shows `code`: its card. Waits for it.
pub fn with(address: &str, code: &str, me: Card) -> Result<Card, String> {
    let call = Call::open(address).map_err(|e| format!("{address}: {e}"))?;
    let none = || "nothing answers there: is a code shown, and is this the right address?".to_string();
    let (guest, hello) = Guest::new(code, me);
    let (key, card) = guest.prove(&call.ask(&hello, ANSWER).ok_or_else(none)?)?;
    Ok(Guest::done(&key, &call.ask(&card, ANSWER).ok_or_else(none)?)?)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn card(name: &str) -> Card {
        Card { key: name.chars().cycle().take(KEY).collect(), name: name.into() }
    }

    fn tries(host: &mut Host, code: &str) -> Result<Card, &'static str> {
        let (guest, hello) = Guest::new(code, card("studio"));
        let (key, proof) = guest.prove(&host.hear(b"w", &hello).unwrap())?;
        Guest::done(&key, &host.hear(b"w", &proof).unwrap())
    }

    #[test]
    fn who_knows_the_code_is_known_from_then_on_and_it_is_good_once() {
        let mut host = Host::new("482 913", card("stage"));
        assert_eq!(tries(&mut host, "482-913"), Ok(card("stage")));
        assert_eq!(host.guest, Some(card("studio")));
        assert_eq!(tries(&mut host, "482913"), Err(OVER));
    }

    #[test]
    fn a_guess_is_counted_and_few_are_allowed() {
        let mut host = Host::new("482913", card("stage"));
        for n in 1..MOST_WRONG {
            assert_eq!((tries(&mut host, "482914"), host.wrong), (Err(NO), n));
        }
        assert_eq!(tries(&mut host, "482914"), Err(OVER));
        assert_eq!(tries(&mut host, "482913"), Err(OVER));
        assert!(host.guest.is_none() && !host.open());
    }

    #[test]
    fn a_card_changed_on_its_way_is_refused_at_either_end() {
        let begin = || {
            let mut host = Host::new("1", card("stage"));
            let (guest, hello) = Guest::new("1", card("studio"));
            let (key, proof) = guest.prove(&host.hear(b"w", &hello).unwrap()).unwrap();
            (host, key, proof)
        };
        let n = begin().2.len();
        for i in 1..n {
            let (mut host, _, mut proof) = begin();
            proof[i] ^= 1;
            assert_eq!((host.hear(b"w", &proof), host.guest), (Some(vec![WRONG]), None), "byte {i}");
        }
        let (mut host, key, proof) = begin();
        let mut answer = host.hear(b"w", &proof).unwrap();
        *answer.last_mut().unwrap() ^= 1;
        assert_eq!(Guest::done(&key, &answer), Err(NO));
        // (a guest's own card is not a host's)
        let (_, key, proof) = begin();
        assert_eq!(Guest::done(&key, &proof), Err(NO));
    }

    #[test]
    fn what_is_out_of_turn_or_nonsense_is_passed_over() {
        let mut host = Host::new("1", card("stage"));
        for m in [&[][..], &[9], &[HELLO], &[HELLO, 1, 2], &[CARD], &[CARD; 80]] {
            assert!(host.hear(b"w", m).is_none());
        }
        for n in 0..100u8 {
            host.hear(&[n], &Guest::new("1", card("x")).1);
        }
        assert!(host.going.len() == MOST_GOING && host.wrong == 0 && host.open());
        let (guest, _) = Guest::new("1", card("x"));
        assert_eq!(guest.prove(&[7]).unwrap_err(), ODD);
    }
}
