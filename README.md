# webhook-emulator

**[☕ Apoie no Ko-fi](https://ko-fi.com/otimitare)**

Local webhook emulator with dashboard, replay and persistence — test webhooks locally without external services. Emulador local de webhook: receba, inspecione, reenvie (replay) e limpe webhooks, tudo no seu computador.

![Python](https://img.shields.io/badge/python-3.8%2B-blue)
![stdlib only](https://img.shields.io/badge/deps-stdlib%20only-green)

Emulador local de webhook com dashboard. Recebe POSTs, guarda cada recebimento
(timestamp, headers, payload) e permite inspecionar, reenviar (replay) e limpar
a lista — tudo localmente, sem depender de serviços externos.

Feito em Python, **somente stdlib** (sem dependências para instalar).

## Como rodar

```bash
python3 server.py
```

O servidor sobe em `http://127.0.0.1:8000/` por padrão. Opções:

```bash
python3 server.py --host 127.0.0.1 --port 8000 --data webhooks.json
```

- `--port`: porta do servidor (padrão `8000`)
- `--host`: interface de escuta (padrão `127.0.0.1`)
- `--data`: arquivo JSON de persistência (padrão `webhooks.json`, na mesma pasta)

Pare com `Ctrl+C`.

## Endpoints

| Método | Rota | O que faz |
|--------|------|-----------|
| GET | `/` | Dashboard web (lista, detalhe, replay, limpar) |
| POST | `/webhook` | Recebe um webhook e guarda (retorna `{"status":"ok","id":N}`) |
| POST | `/hook` | Alias de `/webhook` |
| POST | `/echo` | Endpoint de eco: devolve o corpo recebido (destino padrão do replay) |
| GET | `/api/webhooks` | Lista todos os recebidos (JSON) |
| GET | `/api/webhooks/<id>` | Detalhe de um recebido (JSON) |
| POST | `/api/webhooks/<id>/replay` | Reenvia o payload para `target_url` (JSON no corpo) ou para `/echo` se omitido |
| POST | `/api/clear` | Limpa a lista |
| DELETE | `/api/webhooks` | Limpa a lista |
| GET | `/api/health` | `{"status":"ok","count":N}` |

Cada recebimento guarda: `id`, `timestamp` (UTC, ISO 8601), `method`, `path`,
`content_type`, `headers`, `body` (texto) e `json` (payload parseado, quando válido),
além da lista de `replays` já feitos para ele.

## Como testar com curl

```bash
# 1. Suba o servidor
python3 server.py

# 2. Envie um webhook JSON
curl -X POST http://127.0.0.1:8000/webhook \
  -H "Content-Type: application/json" \
  -d '{"evento":"pedido_criado","pedido_id":42,"valor":59.9}'

# 3. Envie um webhook de texto/form
curl -X POST http://127.0.0.1:8000/hook \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d 'ping=1&origem=teste'

# 4. Liste os recebidos
curl http://127.0.0.1:8000/api/webhooks

# 5. Veja o detalhe do primeiro
curl http://127.0.0.1:8000/api/webhooks/1

# 6. Reenvie (replay) para o eco local
curl -X POST http://127.0.0.1:8000/api/webhooks/1/replay \
  -H "Content-Type: application/json" -d '{}'

# 7. Reenvie para uma URL de destino qualquer
curl -X POST http://127.0.0.1:8000/api/webhooks/1/replay \
  -H "Content-Type: application/json" \
  -d '{"target_url":"https://exemplo.com/meu-endpoint"}'

# 8. Limpe a lista
curl -X POST http://127.0.0.1:8000/api/clear
```

Também dá para usar o dashboard em `http://127.0.0.1:8000/`: a lista atualiza
sozinha a cada 5 segundos, o detalhe mostra payload e headers, e o replay usa a
URL de destino digitada no campo (padrão: o eco local).

## Testes automatizados

```bash
python3 test_webhook_emulator.py
```

O script sobe o servidor numa porta efêmera com um arquivo de dados temporário,
envia POSTs sintéticos, verifica lista, detalhe, replay (eco local e destino
fora do ar) e persistência, e imprime PASS/FAIL por teste. Código de saída `0`
se todos passarem.

## Arquivos

- `server.py` — servidor HTTP (stdlib), API e persistência em JSON
- `index.html` — dashboard web
- `test_webhook_emulator.py` — testes automatizados com dados sintéticos
- `webhooks.json` — dados persistidos (criado na primeira execução)
- `README.md` — este arquivo

## Limitações

- Persistência simples em arquivo JSON (reescreve o arquivo a cada recebimento);
  não é adequado para volume alto nem acesso concorrente intenso.
- Sem autenticação: qualquer um com acesso à porta pode ler, reenviar e limpar
  os webhooks. Use só em rede local/confiável.
- Sem HTTPS.
- O replay envia o corpo original com o `Content-Type` original e os headers
  `X-Webhook-Replay: true` e `X-Webhook-Original-Id: <id>`; não replica todos os
  headers originais (ex.: `Authorization` não é reenviado).
