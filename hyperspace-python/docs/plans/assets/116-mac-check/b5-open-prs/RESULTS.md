# B5 — open PRs

Screen locked, on power. Scratch homes; engine with no window for #887.

## #887 (`3a9a7c88`): shape morph switch — **merge**

Worst engine frame across the first switch since launch, pass line 50 ms (`morph.txt`, `main/`, `pr887/`).

| switch | `main` (94402908) | #887 |
|---|---|---|
| 120-cell → 600-cell | 148 ms | 19 ms |
| Borromean rings → Septafoil knot | 86 ms | 28 ms |

## #896 (`8f0e5083`): the channel node's side pane — **merge**

Driven with `tools/app_driver.py` at `graph.side_w` 260, 380 and 560 with a video and three stills
(`pane-video.png`, `pane-picker.png`, `pane-scrub.png`). Nothing overlaps; the bin, knobs and
menus reflow; the scrub moves the clip; Cancel and Esc close the picker. The hold control was
clicked, its effect not checked.

- Minor fault: at 380 the picker's empty-folder line is cut mid-sentence with no ellipsis
  ("…or drop files in the"). At 260 it is shortened with one.
- Not seen: the bottom strip, under the "window is covered" banner the locked screen raises.
  The known clipping under "black is clear" was therefore not re-checked.
