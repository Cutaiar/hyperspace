# Plan 105 — Reverb G2 controllers: the connect spike

**Status:** spike run on hardware, nothing in the app. The tools are
`tools/wmr_probe.py` and, for the USB dongle, `tools/wmr_bumble.py`. Their
bytes are tested in `tests/devices/test_wmr_probe.py` and
`tests/devices/test_wmr_bumble.py`, the latter against real reports.

## Why

The owner bought a pair of HP Reverb G2 controllers to dance with. The
Joy-Con showed that a motion sensor alone can't give a position that
holds: its double integral ran off the screen within seconds. So these
controllers are only worth building on if something optical can ground
them. Every tracking design (the LED ring seen by the Kinects, or the
body fit's wrists) assumes three things nobody has checked:

1. A Mac can connect to the controllers directly over Bluetooth, with no
   headset.
2. Once connected, they stream their buttons and motion sensors, and say
   how often and how evenly.
3. The LED ring lights without the headset, and we know whether it is
   visible light or infrared, steady or flashing.

Until these are answered, no tracking work should start.

## What the probe does

It follows the connect sequence of Monado's Bluetooth controller driver
(`wmr_bt_controller.c`, `wmr_controller_base.c`, `wmr_controller_hp.c`;
G2 controller id `045e:066a`):

1. Reset the controller's internal state.
2. Restart its tasks.
3. Read firmware blocks 0, 3 and 2. Block 2 is the factory calibration: an
   XOR-ed JSON document with the LEDs' positions and normals and the
   sensors' placement.
4. Turn status reports on, then the motion sensors.

From then on it decodes report `0x01` (44 bytes: buttons, stick, trigger,
grip, battery, a 24-bit accelerometer and gyro, temperature, a 100 ns
sensor clock). It times every report as it arrives. `--check` asks the
eye and phone-camera questions before and after the sensors come on.

Monado sends no LED command over Bluetooth. Whether the ring lights is
the controller's own choice, which is exactly what the spike asks.

## Running it

On the Mac, from `hyperspace-python/`, with the app closed and a TP-Link
UB500 plugged in (macOS's own Bluetooth cannot pair these controllers; see
below):

```bash
P="uv run python tools/wmr_probe.py --dongle usb:2357:0604"   # after tools/wmr_bumble.py --fetch-firmware, once
$P --list --scan-s 180
$P --check --side left  --out reverb-left.json  --record reverb-left.jsonl  --scan-s 180
$P --check --side right --out reverb-right.json --record reverb-right.jsonl --scan-s 180
$P --want 2 --scan-s 600 --out both.json --record both.jsonl   # both at once, a minute of dancing; Ctrl-C ends it
```

Pairing a new controller: hold the Windows button to turn it on. Take off
the battery cover and press the small button near the wrist strap until the
ring flashes half on, half off, while the probe is waiting, with System
Settings closed. A controller that has paired with the dongle needs only
waking (the Windows button, or picking it up), after the probe starts.

Hand back each `*.json`, each `*.<side>-config.json` and the tapes.

## What each answer decides

| Finding | Then |
|---|---|
| Not listed, or won't pair | Look for a cause (the macOS Bluetooth stack, a USB Bluetooth dongle, the headset's radio) before anything else. Without a link there is no project. |
| Listed, but the connect gets no answers (`reset_answered` false) | Compare the write path: hidapi's Bluetooth output reports on macOS, the report id, the length. |
| Answers, calibration parses, `leds` > 0 | The LED model comes for free: no measuring by hand. |
| Sensor rate and gaps | Whether the reports come at an even pace or in bursts, which sets how timestamps work: the sensor's clock versus arrival time. |
| Ring off without the headset | Optical tracking of the ring is out unless an LED command is found. Ground the controllers on the body fit's wrists (`skeleton.py`) instead. |
| Ring visible only on the phone camera | The LEDs are infrared. The Kinects' infrared streams become the candidates (the 360 Kinect's `ir` video, with its projector dimmed), not their colour cameras. |
| Ring visible to the eye, steady | The brief's colour-camera plan stands. |
| Ring flashing | Find the flash's period on the phone's slow-motion video. A 30 Hz camera may alias it. |

## What the controllers said

Run on the MacBook (macOS 26.6, Broadcom BCM4388), with both controllers and
no headset. The evidence is in [`assets/105-reverb-g2/`](assets/105-reverb-g2/):
each side's `--check` findings (`reverb-<side>.json`), each calibration
(`reverb-<side>.<side>-config.json`), the two-controller summary
(`both-dancing.json`), macOS's attempts (`findings-macos-bluetooth.json`), and a filtered
`bluetoothd` log of one failed connect.

**1. Can this Mac connect directly? Not through macOS's Bluetooth; yes
through a USB dongle with our own host stack.**

*macOS's stack.* Neither controller ever paired. Each is a Bluetooth Classic
HID device (a Cypress radio, Bluetooth 4.2, Secure Simple Pairing). In
pairing mode it answers a scan, and a page sent within about 2 s of that
opens a link. Later pages, or any after one failed connect, time out until
the controller is switched off and on. On the link, macOS runs service
discovery before pairing, at security level 0 with no link key. The
controller answers the service search and the first part of its HID record,
then never answers the continuation, and the link closes 5.0 s after it
opened. System Settings, `blueutil`, and IOBluetooth
`openConnection(authenticationRequired: true)` all hit the same daemon order.

*A TP-Link UB500 (Realtek RTL8761B, `2357:0604`) driven by Bumble.* macOS
leaves the dongle alone. Bumble loads its firmware from linux-firmware and
drives it over libusb. `tools/wmr_bumble.py` connects within the 2 s window,
authenticates and encrypts first, then opens HID channels 0x11 and 0x13 with
no service discovery. Both controllers paired on the first try. A paired
controller pages the dongle when woken and opens the channels itself, from
the stored link key, with no pairing mode. `wmr_probe.py --dongle` reads
through it with the same bytes as over hidapi. A controller sleeps after
lying still for a while, and the Windows button or a pick-up wakes it.

**2. Reports and rates.** The controller sends report `0x01` (45 bytes, one
sensor sample each) as soon as the channels open, even before "sensors on".
The connect sequence works as Monado sends it. Reset and restart are
answered, and blocks 0, 3 and 2 read: firmware `1bd08d5` (left) and
`23ce9af` (right), the serials, and the calibration. The decoder's layout
holds against the real controllers: every button bit, the trigger and grip
bytes, and |accel| = 1.00–1.03 g at rest. Two extra facts:

- the report after each sensor restart (two per connect) has all-zero
  sensors, and byte 39 reads `0x02` where normal reports read `0x03`;
- the left's battery byte reads 225–243 and moves, while the right's reads a
  steady 79–84. Its meaning is not known.

| | one controller (right, 78 s) | two at once, left (83 s dancing) | two at once, right |
|---|---|---|---|
| sensor sample rate (its clock) | 199.0 Hz | 200.3 Hz | 199.0 Hz |
| reports arriving | 198.4 Hz | 191.2 Hz | 196.5 Hz |
| arrival gap median / p95 / max | 5.0 / 7.2 / 236 ms | 1.3 / 25 / 47 ms | 2.4 / 25 / 40 ms |
| samples lost (its clock) | 49, all at connect | 760 (4.6 %), spread | 213 (1.3 %) |

With one controller, reports arrive at an even 5 ms. With two, they arrive in
batches about every 25 ms, and a few percent of samples drop, about 9 a
second on the left. The sensor clock (100 ns ticks) stamps every sample, so
timestamps should come from it and not from arrival. The `--check` files'
arrival rates read thousands of Hz because reports queued while a prompt
waited; the probe now times a dongle report by its arrival, and the sensor
figures are unaffected.

**3. The LED ring.** By eye and through a phone's front camera, on both
controllers: steady when on and connected, before and after the sensors come
on. It flashes half on, half off only in pairing mode. Nothing commands it
over Bluetooth, so it does not strobe.

**LED count from the calibration: 32 per controller,** each with a position
and a normal, plus two gyros and two accelerometers.

**Sensors at their limit in the shake: no.** The peaks were 9.5 g and
2,624 °/s (left) and 7.1 g and 1,353 °/s (right), scaled but uncalibrated.
The largest raw value was 3.5 M against the 24-bit limit of 8.4 M.

**Row landed on:** *Ring visible to the eye, steady.* The colour-camera plan
stands, with the LED model free from the calibration. Before building on
it:

- Two controllers need the sensor clock for timestamps, and must tolerate
  about 5 % lost samples and 25 ms batches.
- A phone's front camera has an infrared filter, so the check does not say
  whether the LEDs also emit infrared. The Kinects' infrared streams stay
  untested.
- The dongle should sit away from USB 3 ports.

The dongle road is now the project's: Bumble is a dependency, and the setup
is in `docs/SETUP.md` ("The Reverb G2 controllers").
