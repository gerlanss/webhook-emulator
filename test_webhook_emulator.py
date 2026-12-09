#!/usr/bin/env python3
"""webhook-emulator tests with synthetic data.

Starts the server on an ephemeral port, sends POSTs, and checks:
  1. POST /webhook (JSON) is accepted and shows up in the list
  2. POST /hook (text) is accepted and shows up in the list
  3. GET /api/webhooks/<id> returns the detail with headers and payload
  4. Replay to the local echo endpoint (/echo) works
  5. Replay to an unreachable URL fails in a controlled way (ok=false)
  6. Clearing the list empties /api/webhooks
  7. Persistence: the JSON file contains the received webhooks

Usage: python3 test_webhook_emulator.py
Output: PASS/FAIL per test and a final summary. Exit code 0 if all pass.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 18765
BASE = "http://127.0.0.1:%d" % PORT

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))
    print(("PASS" if ok else "FAIL") + "  " + name + ((" — " + detail) if detail else ""))


def req(method, path, data=None, headers=None):
    body = None
    hdrs = dict(headers or {})
    if data is not None:
        body = data.encode("utf-8") if isinstance(data, str) else data
    r = urllib.request.Request(BASE + path, data=body, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(r, timeout=10) as resp:
            return resp.status, resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", errors="replace")


def wait_up(proc, timeout=10):
    for _ in range(int(timeout * 10)):
        try:
            status, _ = req("GET", "/api/health")
            if status == 200:
                return True
        except Exception:
            pass
        time.sleep(0.1)
    return False


def main():
    tmpdir = tempfile.mkdtemp(prefix="webhook-emulator-test-")
    datafile = os.path.join(tmpdir, "webhooks.json")
    proc = subprocess.Popen(
        [sys.executable, os.path.join(HERE, "server.py"),
         "--host", "127.0.0.1", "--port", str(PORT), "--data", datafile],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        if not wait_up(proc):
            print("FAIL  server did not come up")
            return 1

        # 1. POST /webhook with JSON
        status, body = req("POST", "/webhook",
                           json.dumps({"event": "order_created", "order_id": 42,
                                       "amount": 59.9}),
                           {"Content-Type": "application/json",
                            "X-Source": "synthetic-test"})
        ok = status == 200 and json.loads(body).get("id") == 1
        check("POST /webhook JSON accepted (id=1)", ok, "HTTP %d" % status)

        # 2. POST /hook with plain text
        status, body = req("POST", "/hook", "ping=1&source=test",
                           {"Content-Type": "application/x-www-form-urlencoded"})
        ok = status == 200 and json.loads(body).get("id") == 2
        check("POST /hook text accepted (id=2)", ok, "HTTP %d" % status)

        # 3. List contains the 2 received webhooks
        status, body = req("GET", "/api/webhooks")
        items = json.loads(body) if status == 200 else []
        ok = status == 200 and len(items) == 2
        check("GET /api/webhooks lists 2 received", ok, "%d item(s)" % len(items))

        # 4. Detail of id=1 with headers and payload
        status, body = req("GET", "/api/webhooks/1")
        item = json.loads(body) if status == 200 else {}
        ok = (status == 200
              and item.get("json", {}).get("order_id") == 42
              and item.get("headers", {}).get("X-Source") == "synthetic-test")
        check("GET /api/webhooks/1 detail with payload and header", ok)

        # 5. Dashboard serves HTML
        status, body = req("GET", "/")
        ok = status == 200 and "webhook-emulator" in body and "api/webhooks" in body
        check("GET / dashboard HTML", ok, "HTTP %d" % status)

        # 6. Replay to the local echo (default target)
        status, body = req("POST", "/api/webhooks/1/replay", "{}",
                           {"Content-Type": "application/json"})
        out = json.loads(body) if body else {}
        ok = out.get("ok") is True and out.get("status_code") == 200
        check("Replay id=1 to local /echo", ok,
              "ok=%s status=%s" % (out.get("ok"), out.get("status_code")))

        # 7. Replay recorded on the item
        status, body = req("GET", "/api/webhooks/1")
        item = json.loads(body) if status == 200 else {}
        ok = len(item.get("replays", [])) == 1
        check("Replay recorded on the item", ok)

        # 8. Replay to an unreachable target fails in a controlled way
        status, body = req("POST", "/api/webhooks/2/replay",
                           json.dumps({"target_url": "http://127.0.0.1:1/echo"}),
                           {"Content-Type": "application/json"})
        out = json.loads(body) if body else {}
        ok = out.get("ok") is False and "error" in out
        check("Replay to an unreachable target returns ok=false", ok,
              "HTTP %d" % status)

        # 9. Persistence in the JSON file
        on_disk = []
        if os.path.exists(datafile):
            with open(datafile, encoding="utf-8") as f:
                on_disk = json.load(f)
        ok = len(on_disk) == 2
        check("JSON file persists 2 received", ok,
              "%d item(s) in %s" % (len(on_disk), datafile))

        # 10. Clear the list
        status, body = req("POST", "/api/clear", "{}",
                           {"Content-Type": "application/json"})
        status2, body2 = req("GET", "/api/webhooks")
        ok = status == 200 and json.loads(body2) == []
        check("POST /api/clear empties the list", ok)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    print("\n%d/%d tests passed." % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
