"""Lokalny panel operatora: python -m radio_tools.ui [--host HOST] [--port 8765]."""

import argparse
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit

from radio_tools import files, procedures

HERE = Path(__file__).resolve().parent
STATIC = {"/": ("index.html", "text/html; charset=utf-8"), "/index.html": ("index.html", "text/html; charset=utf-8"), "/draw.js": ("draw.js", "application/javascript; charset=utf-8")}


def initialize_default_procedure() -> None:
    procedure_id = os.environ.get("UI_DEFAULT_PROCEDURE")
    if procedure_id and not procedures._read_state():
        procedures.show_procedure(procedure_id)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = unquote(urlsplit(self.path).path)
        if path in STATIC:
            name, ctype = STATIC[path]
            return self._send(200, (HERE / name).read_bytes(), ctype)
        if path.startswith("/illustrations/"):
            try:
                body, ctype = files.read_illustration(path.removeprefix("/illustrations/"))
            except (FileNotFoundError, PermissionError):
                return self._send(404, b"not found", "text/plain")
            except ValueError:
                return self._send(413, b"illustration too large", "text/plain")
            return self._send(200, body, ctype)
        if path == "/state.json":
            return self._send(200, json.dumps(procedures._read_state(), ensure_ascii=False).encode(), "application/json")
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/krok":
            return self._send(404, b"not found", "text/plain")
        try:
            n = int(json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 0))["krok"])
            st = procedures._read_state()
            if not st.get("kroki"):
                raise ValueError
            st["krok"] = max(1, min(n, len(st["kroki"])))  # wersja bez zmian: UI nie przeładowuje się samo
            tmp = procedures._state_path().with_suffix(".tmp")
            tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
            tmp.replace(procedures._state_path())
            self._send(200, b"{}", "application/json")
        except (ValueError, KeyError, TypeError):
            self._send(400, b"bad request", "text/plain")

    def log_message(self, *_):  # cisza w konsoli
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    initialize_default_procedure()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Panel operatora: http://{args.host}:{args.port}  (Ctrl+C = stop)")
    srv.serve_forever()


if __name__ == "__main__":
    main()
