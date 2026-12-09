# webhook-emulator

**[☕ Support on Ko-fi](https://ko-fi.com/otimitare)**

Local webhook emulator with dashboard, replay and persistence — test webhooks locally without external services.

![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![stdlib only](https://img.shields.io/badge/deps-stdlib%20only-green)

Local webhook emulator with a dashboard. It receives POSTs, stores each
delivery (timestamp, headers, payload) and lets you inspect, resend
(replay) and clear the list — all locally, without depending on external
services.

Built in Python, **stdlib only** (no dependencies to install).

## How to run

```bash
python3 server.py
```

The server starts at `http://127.0.0.1:8000/` by default. Options:

```bash
python3 server.py --host 127.0.0.1 --port 8000 --data webhooks.json
```

- `--port`: server port (default `8000`)
- `--host`: listen interface (default `127.0.0.1`)
- `--data`: JSON persistence file (default `webhooks.json`, in the same folder)

Stop with `Ctrl+C`.

## Endpoints

| Method | Route | What it does |
|--------|------|-----------|
| GET | `/` | Web dashboard (list, detail, replay, clear) |
| POST | `/webhook` | Receives a webhook and stores it (returns `{"status":"ok","id":N}`) |
| POST | `/hook` | Alias for `/webhook` |
| POST | `/echo` | Echo endpoint: returns the received body (default replay target) |
| GET | `/api/webhooks` | Lists all received webhooks (JSON) |
| GET | `/api/webhooks/<id>` | Detail of one received webhook (JSON) |
| POST | `/api/webhooks/<id>/replay` | Resends the payload to `target_url` (JSON in the body) or to `/echo` if omitted |
| POST | `/api/clear` | Clears the list |
| DELETE | `/api/webhooks` | Clears the list |
| GET | `/api/health` | `{"status":"ok","count":N}` |

Each delivery stores: `id`, `timestamp` (UTC, ISO 8601), `method`, `path`,
`content_type`, `headers`, `body` (text) and `json` (parsed payload, when
valid), plus the list of `replays` already done for it.

## Testing with curl

```bash
# 1. Start the server
python3 server.py

# 2. Send a JSON webhook
curl -X POST http://127.0.0.1:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{"event":"order_created","order_id":42,"amount":59.9}'

# 3. Send a text/form webhook
curl -X POST http://127.0.0.1:8000/hook \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d 'ping=1&source=test'

# 4. List the received webhooks
curl http://127.0.0.1:8000/api/webhooks

# 5. See the detail of the first one
curl http://127.0.0.1:8000/api/webhooks/1

# 6. Resend (replay) to the local echo
curl -X POST http://127.0.0.1:8000/api/webhooks/1/replay \
  -H "Content-Type: application/json" -d '{}'

# 7. Resend to any destination URL
curl -X POST http://127.0.0.1:8000/api/webhooks/1/replay \
  -H "Content-Type: application/json" \
  -d '{"target_url":"https://example.com/my-endpoint"}'

# 8. Clear the list
curl -X POST http://127.0.0.1:8000/api/clear
```

You can also use the dashboard at `http://127.0.0.1:8000/`: the list
refreshes itself every 5 seconds, the detail shows payload and headers,
and replay uses the destination URL typed in the field (default: the
local echo).

## Automated tests

```bash
python3 test_webhook_emulator.py
```

The script starts the server on an ephemeral port with a temporary data
file, sends synthetic POSTs, checks list, detail, replay (local echo and
unreachable destination) and persistence, and prints PASS/FAIL per test.
Exit code `0` if all pass.

## Files

- `server.py` — HTTP server (stdlib), API and JSON persistence
- `index.html` — web dashboard
- `test_webhook_emulator.py` — automated tests with synthetic data
- `webhooks.json` — persisted data (created on first run)
- `README.md` — this file

## Limitations

- Simple persistence in a JSON file (rewrites the file on each delivery);
  not suitable for high volume or heavy concurrent access.
- No authentication: anyone with access to the port can read, resend and
  clear the webhooks. Use only on a local/trusted network.
- No HTTPS.
- Replay sends the original body with the original `Content-Type` and the
  `X-Webhook-Replay: true` and `X-Webhook-Original-Id: <id>` headers; it
  does not replicate all original headers (e.g. `Authorization` is not
  resent).
