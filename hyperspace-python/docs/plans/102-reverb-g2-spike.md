# Plan 102 — Reverb G2 controllers: the connect spike

**Status:** spike, nothing in the app. The tool is `tools/wmr_probe.py`;
its bytes are tested in `tests/devices/test_wmr_probe.py` against a fake
controller, never against a real one.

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

On the Mac, from `hyperspace-python/`, with the app closed:

```bash
uv run python tools/wmr_probe.py --list
uv run python tools/wmr_probe.py --check --side left  --out reverb-left.json  --record reverb-left.jsonl
uv run python tools/wmr_probe.py --check --side right --out reverb-right.json --record reverb-right.jsonl
uv run python tools/wmr_probe.py --record reverb-both.jsonl      # both at once, a minute of dancing
```

Pairing: hold the Windows button to turn it on. Take off the battery
cover and press the small button near the wrist strap until the ring
flashes half on, half off. Then pick it in System Settings ▸ Bluetooth.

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

Run on the MacBook (macOS 26.6, Broadcom BCM4388, Apple's own Bluetooth
stack) with both controllers, no headset, fresh batteries in the left.
The evidence is in [`assets/102-reverb-g2/`](assets/102-reverb-g2/):
`findings.json` and a filtered `bluetoothd` log of one authenticated connect.

**1. Can this Mac connect directly? No, not through macOS's Bluetooth.**
Neither controller ever paired, so neither ever became a HID device and
`--list` never saw one. Each controller is a Bluetooth Classic HID device
(a Cypress radio, Bluetooth 4.2, Secure Simple Pairing). What happens,
every time, for both:

- In pairing mode it answers a scan. macOS lists it, first as "Gamepad",
  then as "Motion controller - Left/Right" once the name comes back.
- A connection opens only if it is made within about 2 s of the controller
  answering a scan. After that, or after one failed connect, every page
  times out until the controller is switched off and on. That is why it
  "disappears" from Nearby Devices.
- On the open link, macOS runs service discovery **before pairing**, at
  security level 0 with no link key. The controller answers the service
  search and the first part of its HID record, then never answers the
  continuation. The link closes exactly 5.0 s after it opened. No pairing
  step (IO capabilities, confirmation, link key) is ever reached. The
  controller then flashes until its pairing window ends and buzzes three
  times.

Things tried: System Settings ▸ Connect (four times, both sides);
`blueutil --pair` in a loop (page timeouts, and its paging hid the
controller from Settings' scan); `blueutil --inquiry` (finds nothing at
all on this macOS); IOBluetooth `openConnection(authenticationRequired:
true)` then `IOBluetoothDevicePair`, fired 2 s after a scan saw the
controller. The last opened the link, but bluetoothd still ran service
discovery first and stalled the same way. The order (discovery, then
pairing) is the daemon's, and nothing an app can call changes it.

**2. Reports, rates, gaps, bursts, lost samples: not measured.** No link
lasted past service discovery. No connect bytes were sent, so the probe's
command layout is still untested against hardware.

**3. The LED ring.** By eye, without the headset: steady when on and not
paired, half-on half-off flashing in pairing mode. The phone-camera check
and the ring with the sensors on were not reached.

**LED count from the calibration: not read.**

**Sensors at their limit in the shake: not reached.**

**Row landed on:** *Not listed, or won't pair.* The cause is the macOS
Bluetooth stack's order (service discovery before pairing) meeting a
controller that stalls discovery on an unauthenticated link. The candidates
that table row names, in the order they cost:

- **Our own Bluetooth stack on a USB dongle.** A user-space host stack
  (Google's Bumble, in Python, over libusb, the same road as the wired 360
  pad) drives the dongle without `bluetoothd`. It can pair first and then
  open the HID channels (L2CAP PSM 0x11 and 0x13) directly, with no
  service discovery. Cost: a dongle Bumble supports and a small spike.
  Untested whether the controller answers once paired.
- **A Linux machine as a bridge.** BlueZ pairs before discovery, and
  Monado's driver reads the controllers there. Reports would reach the Mac
  over the network.
- **No radio at all.** Ground on the body fit's wrists (`skeleton.py`), as
  in the "ring off" row.
