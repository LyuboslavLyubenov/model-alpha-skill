# Model Alpha — Deployment State Snapshot (2026-07-13)

Modal workspace: `lyuboss`. Snapshot taken 2026-07-13 via `modal app list` + targeted curl probes. Re-run `scripts/probe_deployment.sh` to refresh.

## Apps currently deployed

| App ID | Created | State | Tasks | URL |
|---|---|---|---|---|
| `ap-h8S5oL8q6546mmzF4mmXLj` | 2026-07-07 15:08 EEST | deployed | 0 | `https://lyuboss--model-alpha-auth.modal.run` |
| `ap-lPRy7Xpwa7bA73i9D9Mu8r` | 2026-07-08 14:17 EEST | deployed | 0 | `https://lyuboss--model-alpha-x402.modal.run` |

Both at idle (scaled to zero, no in-flight requests) but responding 200 on `/health`.

## URLs and current state

| URL | State | Evidence |
|---|---|---|
| `https://lyuboss--model-alpha-auth.modal.run/health` | **live** | HTTP 200, `{"ok": true, "app": "model-alpha-api"}` |
| `https://lyuboss--model-alpha-auth.modal.run/v1/quota?api_key=test` | **live** | HTTP 200, `{"error": "invalid_or_disabled_key"}` |
| `https://lyuboss--model-alpha-x402.modal.run/health` | **live** | HTTP 200, `{"ok": true, "app": "model-alpha-x402"}` |
| `https://lyuboss--model-alpha-x402.modal.run/skill.md` | **live** | returns markdown agent-skill spec |
| `https://lyuboss--model-alpha-inference.modal.run/health` | **dead** | 10s timeout, no response |
| `https://lyuboss--model-alpha-vllm-serve.modal.run/v1/models` | **dead** | 404 `modal-http: invalid function call` |
| `https://lyuboss--model-alpha-portal.modal.run/health` | **dead** | 404 `modal-http: invalid function call` |
| `https://lyuboss--model-alpha-portal.modal.run/` | **dead** | 404 |
| `https://lyuboss--model-alpha-sglang-serve.modal.run/...` | **dead** | (inferred from source, not probed) |
| `https://lyuboss--model-alpha-llamacpp-serve.modal.run/...` | **dead** | (inferred from source, not probed) |

## Source-of-truth for URLs

URLs are baked into source files. When a URL doesn't resolve, the matching deploy script is the source of truth for whether it's been re-run.

| URL pattern | Source file | Line |
|---|---|---|
| `lyuboss--model-alpha-auth.modal.run` | `model_alpha_api.py` (deploy `@modal.asgi_app(label="model-alpha-auth")`) | 341 |
| `lyuboss--model-alpha-x402.modal.run` | `model_alpha_x402.py` (`@modal.asgi_app(label="model-alpha-x402")`) | 303 |
| `lyuboss--model-alpha-inference.modal.run` | `model_alpha_x402.py` (returned as `inferenceUrl` to clients) | 462 |
| `lyuboss--model-alpha-vllm-serve.modal.run` | `model-alpha-portal/app/config.py` (`VLLM_ENDPOINT` default) | 13 |
| `lyuboss--model-alpha-portal.modal.run` | `model-alpha-portal/deploy_modal.py` (`@modal.asgi_app` no explicit label) | 21 |
| `lyuboss--model-alpha-{vllm,sglang,llamacpp}-serve.modal.run` | `modal_deploy_vllm.py`, `modal_deploy_sglang.py`, `modal_deploy_llamacpp.py`, plus `bench_*.py` and `wake_endpoint.py` | various |

## Restore plan (in priority order)

1. **Restore vLLM inference** — re-run `modal deploy modal_deploy_vllm.py` (or `model_alpha_api.py` if the vLLM code is folded into the auth app). Without this, every chat completion 500s.
2. **Restore FastAPI portal** — re-run `modal deploy model-alpha-portal/deploy_modal.py`. Updates `VLLM_ENDPOINT` env var to point at the new vLLM URL.
3. **Fix x402 signature verification** — see `security-audit-2026-07.md` finding #1. Required before accepting paid traffic.
4. **Set portal secrets** — create `modal secret create model-alpha-secrets JWT_SECRET=... ADMIN_PASSWORD=...` before redeploying portal, otherwise it boots with defaults (security findings #2, #3).

## Historical notes

- 2026-06-14 — `usage.jsonl` shows stream of 500 errors on `/v1/chat/completions` with `Expecting value: line 1 column 1 (char 0)`. Root cause was the same vLLM-cold-start-empty-body issue. Portal was up, vLLM URL was responding but returning empty bodies on first call.
- Earlier build (`modal_serve_auth.log`) failed with `vllm-gguf-plugin>=0.1.0` not findable (only 0.0.1/0.0.2/0.0.3 existed). Final working pin: `vllm-gguf-plugin==0.0.3`, `vllm==0.24.0` in `model_alpha_api.py:38-42`.

## Probe

```bash
bash scripts/probe_deployment.sh
```