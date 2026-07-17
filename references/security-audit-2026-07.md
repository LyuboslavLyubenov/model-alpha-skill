# Model Alpha — Security Audit (2026-07-13)

Full audit performed against `~/Desktop/web3-vuln-dataset/` source on 2026-07-13. 25 findings, ranked by severity. Re-verify after any change to the listed files.

## Critical

### 1. x402 payment signature verification is a no-op
**File:** `model_alpha_x402.py:175-189` (`verify_eip3009_signature`)
**Status:** Confirmed exploitable in production (`lyuboss--model-alpha-x402.modal.run/health` returns 200).
```python
if recovered.lower() != from_addr:
    # In production: reject. In demo: trust the from address.
    pass
return True, from_addr   # ← always succeeds
```
Both `except ImportError` and `except Exception` branches also return `(True, from_addr)`. **A user can submit any forged `from` address + zero-value payload and get a premium `ma-...` key.** The $1 USDC paywall is currently decorative.

**Fix:**
```python
if recovered.lower() != from_addr:
    return False, "signature_recovered_address_mismatch"
```

### 2. JWT secret and admin password use hardcoded defaults
**File:** `model-alpha-portal/app/config.py`
```python
JWT_SECRET = os.getenv("JWT_SECRET", "change-me-in-production-abc123xyz")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "change-me-admin-password")
```
If Modal secret `model-alpha-secrets` was deployed without `JWT_SECRET`, the portal runs with the public default — anyone with the source can forge admin JWTs. Same for `ADMIN_PASSWORD` — login as `admin@modelalpha.ai` with the literal default string.

**Fix:** Add startup assertion in `app/main.py:startup()`:
```python
if JWT_SECRET.startswith("change-me-") or ADMIN_PASSWORD.startswith("change-me-"):
    raise RuntimeError("JWT_SECRET and ADMIN_PASSWORD must be set via Modal secret model-alpha-secrets")
```

### 3. Admin bootstrap creates account silently if missing
**File:** `model-alpha-portal/app/main.py:22-32`
Combined with #2 — if anyone redeploys without env vars, admin is silently created with the public default password.

---

## High

### 4. API keys transmitted in URL query string
**Files:** `model_alpha_api.py:_api_key_from_scope`, `model-alpha-portal/app/auth.py:get_user_from_api_key`
The canonical docs say `?api_key=...`. Combined with CORS `*` (#8) and Modal access logs, the key leaks to:
- Browser history
- Server-side access logs
- Referer headers
- CORS preflight responses

`Authorization: Bearer ...` is *also* supported by `_api_key_from_scope` but not the documented default. Modal's proxy filters `sk-...` prefixes, which is why `ma-` exists — but `ma-` Bearer should still work.

### 5. Bcrypt key-prefix brute-force scales linearly with N
**File:** `model-alpha-portal/app/auth.py:get_user_from_api_key`
Lookup is by `key[:11]` = `"ma-" + 8 hex = 40 bits`. With N users, the search space for prefix matching is `N × 4 billion`. Tolerable at <10K users, degrades after.

### 6. Rate-limiter state lives in-process on the portal container
**File:** `model-alpha-portal/app/limiter.py:RateLimiter`
`_rpm_windows` and `_concurrent` are `defaultdict` in container memory. Multiple portal containers (`@modal.concurrent(max_inputs=100)`) each maintain independent counters — users get N× effective limits.

### 7. JSON-file storage is racy under concurrent writers
**Files:** `model_alpha_api.py:_save_json`, `_load_json`
`api_keys.json`, `invite_codes.json`, `usage.json` use load → modify → save via tmp-rename. Two concurrent writers each load the same snapshot, each save their version, the other's update is silently lost. With `@modal.concurrent(max_inputs=50)` this is expected.

### 8. CORS allows any origin + sensitive headers on auth endpoints
**Files:** `model_alpha_x402.py:_json`, `_cors`
```
access-control-allow-origin: *
access-control-allow-headers: content-type, x-api-key, authorization, payment-signature, payment-required
```
Combined with #4, any malicious site in a user's browser can read a victim's quota/balance if they phish the key. Portal has no CORS at all (different problem).

---

## Medium

### 9. No key rotation / no anomaly detection
Once issued, `ma-...` keys live forever until revoked. No last-used-IP, no per-user anomaly signal.

### 10. EIP-712 payTo address hardcoded
`DEMO_PAY_TO = "0xCfB32a7d01Ca2B4B538C83B2b38656D3502D76EA"` (LeftClaw). Operator rotation requires redeploy. No multisig / split option.

### 11. `/v1/use` accepts self-reported token counts
**File:** `model_alpha_api.py:_handle_use`
Caller passes `tokens_in` / `tokens_out` as query params and ticks the rate-limiter. They can lie (pass 0 to consume no counter). Currently no impact (counters are not billing) but a hazard if usage billing is added.

### 12. vLLM proxy forwards all headers verbatim
**File:** `modal_deploy_vllm.py:69-79`
Strips only `host`. Forwards `Authorization`, `Cookie`, `X-Forwarded-For` to upstream. Also no internal token between portal and vLLM — the URL is hardcoded in `config.py:VLLM_ENDPOINT`, so anyone who knows the Modal URL can hit vLLM directly bypassing the portal.

### 13. Admin endpoints accept api_key in query/body, not header
Same as #4 with `MODEL_ALPHA_ADMIN_KEY` shared secret. URL leaks → full admin powers.

### 14. No request size limits on chat completions
**File:** `model-alpha-portal/app/models.py:ChatCompletionRequest`
`content: str = Field(max_length=100000)` and unbounded `messages: list`. Pydantic validates field-by-field but not total payload size.

---

## Lower / Hardening

### 15. No CSP / security headers on portal HTML
`dashboard.html` served as `text/html` with no `X-Frame-Options`, `Content-Security-Policy`, `Strict-Transport-Security`. Clickjacking risk if dashboard is ever embedded.

### 16. No structured logging of auth failures
Failed `/v1/register`, `/login`, `/v1/quota` with bad keys aren't logged with enough signal to detect brute force. No rate limit on `POST /login`.

### 17. Invitation codes are 32 bits
`INVITE-XXXXXXXX` (8 hex) is brute-forceable in seconds. No rate-limit on `POST /v1/register` → enumeration is feasible.

### 18. JWT lifetime 24h, no refresh / revocation list
Stolen JWTs valid for 24h even if password is rotated. No `jti` blacklist.

### 19. SQLite per-request connection
`get_db()` opens a new connection per request. With `@modal.concurrent(max_inputs=100)` this exhausts file handles / starves under load.

### 20. `HTMLResponse(open(...).read())` loads template per request
**File:** `model-alpha-portal/app/main.py:36` — not a security issue, but fragile path.

### 21. agent_name returned in plaintext in `/admin/usage`
Minor info disclosure.

### 22. No SRI / integrity check on Modal volume contents
**`/models` volume shared across containers.** Anyone with `modal volume` write access on the same workspace can swap `cleaned_v12_q4km.gguf` for a backdoored one and serve from a fresh container boot.

### 23. `chat_template.jinja` / `tokenizer_config.json` not validated
**File:** `modal_deploy_vllm.py:44` passes `--trust-remote-code`. Combined with #22, an attacker who can write to the volume can ship a malicious `tokenization.py` that runs at model load.

### 24. No max-file-size on `messages[*].content`
Pydantic validates length but streaming chunks could still OOM the proxy.

### 25. Logs not rotated
`usage.jsonl` grows unbounded on the volume. No log rotation / archival.

---

## Quick fix priority

| # | Fix | Effort |
|---|---|---|
| 1 | Make `verify_eip3009_signature` reject on `recovered != from_addr` and on any `Exception` | 5 min |
| 2 | Refuse to start portal if `JWT_SECRET` or `ADMIN_PASSWORD` equals defaults | 15 min |
| 4 + 8 | Move API keys out of query strings; switch CORS to origin allowlist | 1 h |
| 7 | Move JSON-file storage to SQLite or Modal Dict with proper locking | 2 h |
| 6 | Move rate limiter to Redis / Modal Dict | 2 h |
| 17 | Rate-limit `POST /v1/register` per IP (1 attempt / 10s) | 30 min |
| 12 | Add internal token between portal and vLLM, validate on proxy | 1 h |
| 22 + 23 | Volume integrity check + drop `--trust-remote-code` for vLLM | 1 h |

---

## Re-audit triggers

Re-run this audit whenever any of these files change:
- `model_alpha_api.py`
- `model_alpha_x402.py`
- `model-alpha-portal/app/{auth,config,main,limiter,models}.py`
- `model-alpha-portal/app/routes/{auth,keys,proxy,admin}.py`
- `modal_deploy_vllm.py` (and the sglang/llamacpp variants)

Or whenever a new Modal app is added to the `lyuboss` workspace.