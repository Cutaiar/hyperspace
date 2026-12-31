"""The control API over ZeroMQ, on one machine (DECISIONS, "The transport is
ZeroMQ").

- `server`: `ControlDevice`, the app's own ``control`` device, whose
  sockets the channel's thread keeps (`channelnative`) and whose messages the
  frame thread reads in the scene-setter slot; it hands each
  batch to the registry's `ClientsDevice` and moves the `surface` package's
  messages, never landing anything itself.
- `client`: a Python client of the protocol, which imports nothing of the
  engine's.

This is the package's one transport adapter: the `surface` modules above it
name no transport, and nothing in the engine imports this one but the device
registry's kind table (`devices.kinds`). The server
imports no `zmq`; the clients do."""
