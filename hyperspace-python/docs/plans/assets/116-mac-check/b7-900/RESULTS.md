# B7 — #900 (`cadcc9d0`): a panel that does not wait for the engine — **merge into #846's branch**

Trimmed by the owner to two checks. On AC power, load 3.2, built-in display (120 Hz).

## 1. First opens, real home

One panel, driven from inside (`tools/panel_harness.py`), from an engine start; opens 12 s apart so
`probe panels`' 10 s window holds one each. Longest panel frame, ms; `p235`.

| first open | #900 | #846 alone (`71659bbe`) |
|---|---|---|
| GRAPH (panel start) | 57 | 720 |
| HANDS | 24 | 148 |
| SEQ | 25 | 98 |
| output | 22 | 112 |
| audio | 28 | 54 |
| system | 24 | 94 |
| routing | 26 | 72 |
| players | 25 | 39 |
| loadable | 25 | 99 |
| shape node's pane | **249** | 473 |

Engine during the #900 pass: 60 Hz, p99 18.7 ms, worst 21.3. Raw files: `probe-900/`, `probe-846/`.

**The shape node's pane is the one open over 100 ms.** Its frame is 237 ms of CPU in `draw`, the
same amount with and without #900, so #900 did not cause it; #900 removes the wait around it.
Not diagnosed further. With #900, #846 passes M1's 100 ms on every side-pane section, not on the
shape node's pane.

## 2. Actions that must still wait, scratch home

| action | result |
|---|---|
| cable from LFO 1 let go on collapsed `rings.1` | **pass**: 11 ports offered, 5 allowed, connected (`mod:rings.1.on`) |
| Delete on the microphone's interface node, menu never opened | **pass**: removal question named it and its analyzer; Cancel kept both |

The picker and the Delete were driven from inside the panel (the picker's own calls, a real Delete
key in the editor), not with macOS input. Evidence: `check2-report.json`, `check2-delete.png`.

## Also seen
`~/Hyperspace/machine.json` was rewritten during the real-home pass (its modification time moved).
Nothing was saved by hand and the file was not read; a running app writes it itself.
