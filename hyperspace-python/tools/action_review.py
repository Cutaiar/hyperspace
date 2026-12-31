"""Describe what was done at the panel, and export it as training pairs.

    uv run python tools/action_review.py                  # the review page, in a browser
    uv run python tools/action_review.py --export out.jsonl   # the pairs of every reviewed log

The logs are this Mac's, in ``<machine>/actions/`` (``--dir``: elsewhere);
each log's review is saved beside it (`action_pairs`). The page is served on
127.0.0.1 alone, to whoever has the key in the address this prints, and needs no
engine."""

from __future__ import annotations

import argparse
import hmac
import json
import secrets
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hyperspace import actionlog
from hyperspace.library import home
from tools import action_pairs

PAGE = Path(__file__).with_name("action_review.html")
PORT = 8765


def logs(folder: Path) -> list[Path]:
    return sorted(folder.glob("*" + actionlog.SUFFIX), reverse=True)


def export(folder: Path) -> tuple[str, dict[str, int]]:
    """Every reviewed log's pairs as JSON lines, and what was left out."""
    lines, left = [], {"not sayable": 0, "no change": 0, "unreadable logs": 0}
    for path in reversed(logs(folder)):
        if not action_pairs.review_path(path).exists():
            continue
        try:
            got, missed = action_pairs.pairs(path)
        except (OSError, ValueError):
            left["unreadable logs"] += 1
            continue
        lines += [json.dumps(x, ensure_ascii=False) for x in got]
        for k, v in missed.items():
            left[k] += v
    return "".join(x + "\n" for x in lines), left


def view(path: Path, review: dict | None = None, resplit: float | None = None) -> dict:
    """One log as the page draws it; a `review` sent is saved first."""
    us = action_pairs.units(actionlog.read(path))
    if review is not None:
        if resplit is not None:
            review = {**review, "idle": resplit, "starts": action_pairs.starts(us, resplit)}
        action_pairs.save_review(path, review)
    else:
        review = action_pairs.load_review(path, us)
    return {"name": path.name, "review": review,
            "stretches": action_pairs.stretches(us, review)}


def handler(folder: Path, key: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args) -> None:
            pass

        def _send(self, code: int, body: str, kind: str = "application/json") -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _local(self) -> bool:
            """Asked by this address, which a page elsewhere that resolves its own
            name to 127.0.0.1 is not, and with the key, which another account on
            this Mac has not."""
            port = self.server.server_address[1]
            given = self.headers.get("X-Key") or parse_qs(urlparse(self.path).query).get("key", [""])[0]
            if (self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")
                    and hmac.compare_digest(given.encode(), key.encode())):
                return True
            self._send(403, '{"error":"open the address action_review.py printed"}')
            return False

        def _log(self) -> Path | None:
            name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
            path = next((p for p in logs(folder) if p.name == name), None)
            if path is None:
                self._send(404, '{"error":"no such log"}')
            return path

        def do_GET(self) -> None:
            if not self._local():
                return
            route = urlparse(self.path).path
            try:
                if route == "/":
                    self._send(200, PAGE.read_text(encoding="utf-8"), "text/html")
                elif route == "/api/logs":
                    self._send(200, json.dumps({"folder": str(folder),
                                                "logs": [p.name for p in logs(folder)]}))
                elif route == "/api/log":
                    if (path := self._log()) is not None:
                        self._send(200, json.dumps(view(path)))
                elif route == "/api/export":
                    text, left = export(folder)
                    target = folder / "pairs" / "pairs.jsonl"
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(text, encoding="utf-8")
                    self._send(200, json.dumps({"file": str(target), "pairs": text.count("\n"),
                                                "left": left}))
                else:
                    self._send(404, '{"error":"not found"}')
            except (OSError, ValueError) as e:
                self._send(500, json.dumps({"error": str(e)}))

        def do_POST(self) -> None:
            if not self._local():
                return
            # a JSON type is what another site's page cannot send unasked
            if self.headers.get("Content-Type") != "application/json":
                self._send(415, '{"error":"JSON only"}')
                return
            if urlparse(self.path).path != "/api/log" or (path := self._log()) is None:
                return
            try:
                got = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                self._send(200, json.dumps(view(path, got["review"], got.get("resplit"))))
            except (OSError, ValueError, KeyError, TypeError) as e:
                self._send(400, json.dumps({"error": str(e)}))

    return Handler


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", type=Path, default=None, help="the logs' folder")
    ap.add_argument("--export", type=Path, metavar="FILE", help="write the pairs and leave")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--no-open", action="store_true", help="do not open a browser")
    args = ap.parse_args(argv)
    folder = args.dir or home() / actionlog.FOLDER
    if args.export:
        text, left = export(folder)
        args.export.write_text(text, encoding="utf-8")
        print(f"{text.count(chr(10))} pairs → {args.export}; left out: {left}")
        return 0
    key = secrets.token_urlsafe(16)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), handler(folder, key))
    url = f"http://127.0.0.1:{server.server_address[1]}/?key={key}"
    print(f"reviewing {folder} at {url} (Ctrl+C to stop)")
    if not args.no_open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
