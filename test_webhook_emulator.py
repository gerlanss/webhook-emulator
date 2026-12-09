#!/usr/bin/env python3
"""Testes do webhook-emulator com dados sinteticos.

Sobe o servidor numa porta efemera, envia POSTs, e verifica:
  1. POST /webhook (JSON) e aceito e aparece na lista
  2. POST /hook (texto) e aceito e aparece na lista
  3. GET /api/webhooks/<id> devolve o detalhe com headers e payload
  4. Replay para o endpoint de eco local (/echo) funciona
  5. Replay para URL fora do ar falha de forma controlada (ok=false)
  6. Limpar a lista esvazia /api/webhooks
  7. Persistencia: o arquivo JSON contem os recebidos

Uso: python3 test_webhook_emulator.py
Saida: PASS/FAIL por teste e resumo final. Codigo de saida 0 se tudo passar.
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
            print("FAIL  servidor nao subiu")
            return 1

        # 1. POST /webhook com JSON
        status, body = req("POST", "/webhook",
                           json.dumps({"evento": "pedido_criado", "pedido_id": 42,
                                       "valor": 59.9}),
                           {"Content-Type": "application/json",
                            "X-Origem": "teste-sintetico"})
        ok = status == 200 and json.loads(body).get("id") == 1
        check("POST /webhook JSON aceito (id=1)", ok, "HTTP %d" % status)

        # 2. POST /hook com texto simples
        status, body = req("POST", "/hook", "ping=1&origem=teste",
                           {"Content-Type": "application/x-www-form-urlencoded"})
        ok = status == 200 and json.loads(body).get("id") == 2
        check("POST /hook texto aceito (id=2)", ok, "HTTP %d" % status)

        # 3. Lista contem os 2 recebidos
        status, body = req("GET", "/api/webhooks")
        items = json.loads(body) if status == 200 else []
        ok = status == 200 and len(items) == 2
        check("GET /api/webhooks lista 2 recebidos", ok, "%d item(ns)" % len(items))

        # 4. Detalhe do id=1 com headers e payload
        status, body = req("GET", "/api/webhooks/1")
        item = json.loads(body) if status == 200 else {}
        ok = (status == 200
              and item.get("json", {}).get("pedido_id") == 42
              and item.get("headers", {}).get("X-Origem") == "teste-sintetico")
        check("GET /api/webhooks/1 detalhe com payload e header", ok)

        # 5. Dashboard responde HTML
        status, body = req("GET", "/")
        ok = status == 200 and "webhook-emulator" in body and "api/webhooks" in body
        check("GET / dashboard HTML", ok, "HTTP %d" % status)

        # 6. Replay para o eco local (destino padrao)
        status, body = req("POST", "/api/webhooks/1/replay", "{}",
                           {"Content-Type": "application/json"})
        out = json.loads(body) if body else {}
        ok = out.get("ok") is True and out.get("status_code") == 200
        check("Replay id=1 para /echo local", ok,
              "ok=%s status=%s" % (out.get("ok"), out.get("status_code")))

        # 7. Replay registrado no item
        status, body = req("GET", "/api/webhooks/1")
        item = json.loads(body) if status == 200 else {}
        ok = len(item.get("replays", [])) == 1
        check("Replay registrado no item", ok)

        # 8. Replay para destino fora do ar falha de forma controlada
        status, body = req("POST", "/api/webhooks/2/replay",
                           json.dumps({"target_url": "http://127.0.0.1:1/echo"}),
                           {"Content-Type": "application/json"})
        out = json.loads(body) if body else {}
        ok = out.get("ok") is False and "error" in out
        check("Replay para destino fora do ar retorna ok=false", ok,
              "HTTP %d" % status)

        # 9. Persistencia em arquivo JSON
        on_disk = []
        if os.path.exists(datafile):
            with open(datafile, encoding="utf-8") as f:
                on_disk = json.load(f)
        ok = len(on_disk) == 2
        check("Arquivo JSON persiste 2 recebidos", ok,
              "%d item(ns) em %s" % (len(on_disk), datafile))

        # 10. Limpar a lista
        status, body = req("POST", "/api/clear", "{}",
                           {"Content-Type": "application/json"})
        status2, body2 = req("GET", "/api/webhooks")
        ok = status == 200 and json.loads(body2) == []
        check("POST /api/clear esvazia a lista", ok)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()

    passed = sum(1 for _, ok, _ in results if ok)
    print("\n%d/%d testes passaram." % (passed, len(results)))
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
