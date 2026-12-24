# B4 — merged changes on `main` (94402908), trimmed

The owner cut this block to the golden frames and a short window-handling check.

## `pytest --all`

9759 passed, 309 skipped, 15 failed (screen locked, load about 60 from the run itself).
Rerun one at a time: 5 pass (load), 10 fail every time (`rerun.txt`).

| failing | what it is | new? |
|---|---|---|
| `test_golden_frames` × 8 jobs, "goldens not drawn" | DEBT `golden-manifest-old-states`: the manifest holds eight output states, the tool draws two. The golden test protects nothing until it is re-recorded on this Mac | known |
| `test_glfw_reads::test_a_frames_reads_of_keys_mouse_and_windows_never_let_go_of_the_lock` | `glfwGetCocoaWindow` is called without the held lock (`hyperspace/overlay.py:143`) | new fault, small |
| `test_type_ratchet::test_no_new_complaint_in_the_app` | `hyperspace/pinch.py:74`: one more `NSEvent` import complaint than the baseline; likely this Mac's stubs (inferred) | new on a Mac |

Passed alone (load only): `test_file_watch` (will not start), `test_engine` (SIGUSR1 dumps),
`test_panel_killed`, `test_panel_process` (engine goes), `test_shape_store` (reads back).

## Window handling

Waiting for the screen to be unlocked.

## Not run (owner's trim)

Mandelbrot and body-fit builds, shape store cold launch, save panel.
