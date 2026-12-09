#!/usr/bin/env python3
"""Emulador local de webhook com dashboard.

Somente stdlib Python. Recebe POST em /webhook e /hook, guarda cada
recebimento (timestamp, headers, payload) em memoria e em arquivo JSON
(webhooks.json), expoe um dashboard em / e uma API JSON em /api/*.

Uso:
    python3 server.py [--port 8000] [--host 127.0.0.1] [--data webhooks.json]
"""
import argparse
import json
import os
import sys
import threading
import urllib.request
import urllib.error
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATA = os.path.join(HERE, "webhooks.json")


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Store:
    """Lista de webhooks recebidos, com persistencia em JSON."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        self.items = []
        self.next_id = 1
        self.load()

    def load(self):
        if os.path.exists(self.path):
            try:
                with open(self.path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    self.items = data
                    ids = [i.get("id", 0) for i in data if isinstance(i, dict)]
                    self.next_id = (max(ids) + 1) if ids else 1
            except (json.JSONDecodeError, OSError):
                self.items = []

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.items, f, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def add(self, entry):
        with self.lock:
            entry["id"] = self.next_id
            self.next_id += 1
            self.items.append(entry)
            self.save()
            return entry

    def get(self, entry_id):
        with self.lock:
            for item in self.items:
                if item["id"] == entry_id:
                    return item
        return None

    def all(self):
        with self.lock:
            return list(self.items)

    def clear(self):
        with self.lock:
            self.items = []
            self.next_id = 1
            self.save()

    def record_replay(self, entry_id, result):
        with self.lock:
            for item in self.items:
                if item["id"] == entry_id:
                    item.setdefault("replays", []).append(result)
                    self.save()
                    return item
        return None


STORE = None  # preenchido em main()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # -- utilidades -----------------------------------------------------
    def log_message(self, fmt, *args):  # silencioso por padrao
        sys.stderr.write("[%s] %s\n" % (now_iso(), fmt % args))

    def _send_json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_text(self, status, text, content_type="text/html; charset=utf-8"):
        body = text.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length > 0 else b""

    # -- GET ------------------------------------------------------------
    def do_GET(self):
        if self.path in ("/", "/index.html"):
            index = os.path.join(HERE, "index.html")
            try:
                with open(index, "r", encoding="utf-8") as f:
                    self._send_text(200, f.read())
            except OSError:
                self._send_text(200, "<h1>webhook-emulator</h1><p>index.html nao encontrado.</p>")
        elif self.path == "/api/webhooks":
            self._send_json(200, STORE.all())
        elif self.path.startswith("/api/webhooks/"):
            try:
                entry_id = int(self.path.rsplit("/", 1)[-1])
            except ValueError:
                return self._send_json(400, {"error": "id invalido"})
            entry = STORE.get(entry_id)
            if entry is None:
                return self._send_json(404, {"error": "webhook nao encontrado"})
            self._send_json(200, entry)
        elif self.path == "/api/health":
            self._send_json(200, {"status": "ok", "count": len(STORE.all())})
        else:
            self._send_json(404, {"error": "rota nao encontrada"})

    # -- POST -----------------------------------------------------------
    def do_POST(self):
        if self.path in ("/webhook", "/hook"):
            raw = self._read_body()
            text = raw.decode("utf-8", errors="replace")
            parsed = None
            ctype = self.headers.get("Content-Type", "")
            if "json" in ctype or text.strip().startswith(("{", "[")):
                try:
                    parsed = json.loads(text)
                except json.JSONDecodeError:
                    parsed = None
            entry = {
                "timestamp": now_iso(),
                "method": "POST",
                "path": self.path,
                "content_type": ctype,
                "headers": dict(self.headers.items()),
                "body": text,
                "json": parsed,
                "replays": [],
            }
            entry = STORE.add(entry)
            self._send_json(200, {"status": "ok", "id": entry["id"]})
        elif self.path == "/echo":
            # Endpoint de eco local: devolve o que recebeu. Usado como
            # destino padrao do replay.
            raw = self._read_body()
            text = raw.decode("utf-8", errors="replace")
            self._send_json(200, {"echo": True, "received": text,
                                  "content_type": self.headers.get("Content-Type", "")})
        elif self.path.startswith("/api/webhooks/") and self.path.endswith("/replay"):
            try:
                entry_id = int(self.path.split("/")[3])
            except (ValueError, IndexError):
                return self._send_json(400, {"error": "id invalido"})
            entry = STORE.get(entry_id)
            if entry is None:
                return self._send_json(404, {"error": "webhook nao encontrado"})
            raw = self._read_body()
            target = None
            if raw:
                try:
                    target = json.loads(raw.decode("utf-8")).get("target_url")
                except (json.JSONDecodeError, AttributeError):
                    target = None
            if not target:
                host = self.headers.get("Host", "127.0.0.1")
                target = "http://%s/echo" % host
            result = self._do_replay(entry, target)
            STORE.record_replay(entry_id, result)
            self._send_json(result.get("status_code", 502) if result.get("ok") else 502,
                            result)
        elif self.path == "/api/clear":
            STORE.clear()
            self._send_json(200, {"status": "ok", "cleared": True})
        else:
            self._send_json(404, {"error": "rota nao encontrada"})

    def _do_replay(self, entry, target):
        """Reenvia o payload original para a URL de destino."""
        body = entry["body"].encode("utf-8")
        req = urllib.request.Request(target, data=body, method="POST")
        ctype = entry.get("content_type") or "application/json"
        req.add_header("Content-Type", ctype)
        req.add_header("X-Webhook-Replay", "true")
        req.add_header("X-Webhook-Original-Id", str(entry["id"]))
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                resp_body = resp.read().decode("utf-8", errors="replace")
                return {"ok": True, "target_url": target,
                        "status_code": resp.status,
                        "response_body": resp_body[:2000],
                        "timestamp": now_iso()}
        except urllib.error.HTTPError as e:
            return {"ok": False, "target_url": target,
                    "status_code": e.code,
                    "response_body": e.read().decode("utf-8", errors="replace")[:2000],
                    "timestamp": now_iso()}
        except Exception as e:  # destino fora do ar, URL invalida etc.
            return {"ok": False, "target_url": target, "status_code": None,
                    "error": str(e), "timestamp": now_iso()}

    # -- DELETE ---------------------------------------------------------
    def do_DELETE(self):
        if self.path == "/api/webhooks":
            STORE.clear()
            self._send_json(200, {"status": "ok", "cleared": True})
        else:
            self._send_json(404, {"error": "rota nao encontrada"})


def main():
    global STORE
    parser = argparse.ArgumentParser(description="Emulador local de webhook")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--data", default=DEFAULT_DATA,
                        help="arquivo JSON de persistencia")
    args = parser.parse_args()

    STORE = Store(args.data)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print("webhook-emulator rodando em http://%s:%d/" % (args.host, args.port))
    print("POST /webhook  |  dashboard em /  |  dados em %s" % args.data)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nEncerrando.")
        server.shutdown()


if __name__ == "__main__":
    main()
