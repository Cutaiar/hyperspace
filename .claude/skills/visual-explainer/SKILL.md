---
name: visual-explainer
description: Explain a large or dense change as a short visual walkthrough — a handful of numbered pictures (node diagrams and real app screenshots), each with a one-line caption, readable in five minutes. Use whenever the owner asks to understand, be walked through, or have explained a big change, a merged PR, a plan or a design ("explain this visually", "what changed", "I need to understand this", "show me, not text"), and whenever an explanation would otherwise be several screens of prose. Also for proposing a design as before/after boards.
---

# Visual explainer

The owner reads pictures faster than prose. The job is a page of five to
nine pictures that leaves them able to say what changed and how to do
things now. It is not documentation: nothing in it is a source of truth, and
it is not committed to the repository.

`template.html` is the page's skeleton with its styles and the diagram
helper; `shot.js` takes the one look before publishing.

## 1. Find out what is true first

A walkthrough of a change that is wrong is worse than a wall of text.

- Read the code on the branch the change is on (after a merge, `origin/main`,
  not a branch that may be gone), then the plan. Where the plan and the code
  disagree, the code is what the page shows.
- Collect the real names: the menu item as the menu spells it, the group's
  name, the pin's label, the param id. A picture with an invented label
  teaches the wrong word.
- List what was removed, what replaced each removed thing, what a person
  must now do by hand, and what is not known. Those four lists are the page.

## 2. Choose the pictures

One idea per picture. Order them as the owner would meet them:

1. **Before and after**, side by side, of the smallest thing that shows the
   change (two nodes, not the whole graph). The removed parts in red, struck
   through.
2. **The default case now**: what they see when they do nothing.
3. **Each new way of doing a thing**, one picture each, the simplest first.
   A gesture is a sketch of the menu, an arrow, and what it produces.
4. **Inside** anything that is folded, grouped or hidden.
5. **Where the controls are.** A cropped screenshot of the pane beside
   callouts that name its parts.
6. **Variations as rows**: the same few nodes arranged three ways, each row
   labelled with what it achieves. This replaces a paragraph of "if you
   want X, do Y".
7. **Was → now**, one row per thing that moved, the old struck through in
   red, the new in the accent. A consequence goes in small type under it.
8. **What they must do**, unnumbered, as tick boxes: migrations, hand
   checks, a restart.

Cut any picture that does not change what the owner would do or say.

## 3. Diagram or screenshot

- **A screenshot** proves the thing exists and shows what it is called. Take
  it with the `drive-the-app` skill, or reuse one the change already has.
  Crop hard, to the nodes or the pane that matter; a whole window at page
  width is unreadable.
- **A diagram** explains wiring. Draw it with `draw()` from the template.
- Label every figure `real app` or `diagram` (the `kind` chip). Never let a
  drawing pass for a capture.

## 4. Why the diagrams read cleanly

The app's canvas has to show everything that exists. A diagram shows only
what the sentence under it is about.

- **Few nodes.** Three to eight. Leave out the camera, the controllers and
  anything else the point does not need.
- **Left to right, sources to sinks**, on a loose grid: nodes in columns,
  rows about 100 px apart, so cables run mostly level and cross rarely. Move
  a node to remove a crossing before accepting one.
- **Colour means type, always the same**: picture teal, geometry amber,
  depth violet, camera blue; red only for what was removed; amber outline
  (`hot`) for the one node the picture is about.
- **Header colour means family**: scene and geometry brown, picture nodes
  dark green, outputs slate.
- **Real labels**, as the app spells them. Only the ports that matter.
- **Dashed** for the bus cables and for anything removed.
- **A note on the drawing** (amber, 13 px) where one phrase saves a caption.

## 5. Words

- A heading says what the picture shows. A caption is one or two sentences,
  in the words the owner uses, with the menu path or control name in bold.
- Under 400 words for the whole page. If a section needs a paragraph, it
  needs another picture.
- The header says where the change is (merged, open, not built) and
  anything to do before using it.
- The footer says which pictures are drawings, what the screenshots cannot
  show (speed, on software GL), and what the page does not know.
- Say where the build differs from an earlier design, on the picture it
  concerns.

## 6. Build and publish

1. Copy `template.html` to a scratch folder as `index.html`; put the cropped
   screenshots beside it (PNG, cropped with PIL).
2. Fill it in. Keep the tokens in `:root`; the page is dark on purpose, to
   sit with the app's canvas.
3. `node .claude/skills/visual-explainer/shot.js index.html full.png` and
   look once: clipped diagrams, text over a node, an image too small to
   read. Fix what it shows. Do not loop.
4. Publish it as an artifact from the files (the artifacts server's `guide`
   first, as it asks) and give the owner the link with one line per
   picture. Where no artifact server is there, send the PNGs of each
   section instead.

A half-width figure needs `min-width:0` on its `svg` (the `.pair` rule in
the template) or it scrolls inside its box.

## Not this way

- A summary in chat with the pictures as decoration. The pictures are the
  explanation.
- One large diagram of everything.
- A mockup of something not built, shown without saying so.
- A second or third screenshot pass to polish.
