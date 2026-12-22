"""Browsers on the control API: a bridge process between a browser and the
engine (DECISIONS, "Browsers reach the engine through a bridge process").

- `bridge`: the bridge, ``python -m hyperspace.browser.bridge``; HTTP and a
  WebSocket to the browser, ZeroMQ to the engine through
  `surface/wire/client.py`, each browser an engine client of its own.
- ``page.html`` and ``page.js``: the one page it serves.

Nothing of the engine's is imported here: the bridge loads the wire client
by its path, and the engine imports nothing of this package."""
