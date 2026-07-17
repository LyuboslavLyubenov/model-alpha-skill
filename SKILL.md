---
name: model-alpha-api
description: Operate the Model Alpha Solidity vulnerability-detection API (free-only since 2026-07-13, x402 paid tier retired) — registration, audit calls, quota, admin actions, and deployment-state verification. Use whenever working with Model Alpha endpoints, Modal-hosted inference for fine-tuned Qwen3.5-8B, or when the user mentions radionmodel / model-alpha / ma-... keys.
category: model-alpha
version: 4.2.0
author: Hermes Agent
tags: [model-alpha, modal, inference, solidity, vulnerability, audit, api, cli]
---

# Model Alpha API

Solidity vulnerability-detection API serving a fine-tuned Qwen3.5-8B (`cleaned_v12_q4km.gguf`). Hosted on Modal under the `lyuboss` workspace, OpenAI-compatible chat shape, invite-gated, **free-only as of 2026-07-13** (x402 paid tier removed).

This skill bundles everything needed to operate the deployment, **as one piece — never split CLI and skill across sessions.** When the skill carries a CLI, the skill IS the CLI:

- **`scripts/model_alpha_cli.py`** — user-facing CLI (stdlib only). Shells out to the JS tool directly — **no Python wrapper**. See "Why no Python wrapper" below.
- **`solidity-graph/get_function_graph.js` (+ package.json)** — the actual JS call-graph extractor. Bundle location is `<skill>/solidity-graph/` (sibling of `scripts/`).
- **`scripts/bootstrap.sh`** — installs the CLI to `~/.local/bin`
- **`scripts/probe_deployment.sh`** — health probe for every URL
- **`references/`** — full security audit + deployment state docs + SFT format spec + modal/test gotchas

**Load the skill, run bootstrap, then use the CLI.** That's the whole flow.

> **Why no Python wrapper around the JS tool.** Lyubo's preference (enforced 2026-07-16): when a JS tool already exposes a callable function (e.g. `analyzeSolidityContract()`), the CLI shells out to the `.js` file directly via `node -e`. Don't add an intermediate `scripts/solidity_graph.py` wrapper for "cleanliness" — that just adds another file to maintain. The CLI's `_audit_per_function` writes stdin to a temp `.sol` file, calls `node -e "const { analyzeSolidityContract } = require('<bundled js>'); ..."`, parses the JSON, formats each function as SFT, and POSTs. ~50 lines total, no abstraction layer.

> **Skill + CLI must travel together.** A skill that documents endpoints without shipping the working CLI is half-finished. If the user needs to *call* the API, ship the CLI inside the skill (`scripts/<name>.py` + `bootstrap.sh` to symlink). Don't make the user choose between them.

---

## When to load this skill

- User asks to register a Model Alpha agent, check quota, call the audit endpoint, or run admin ops
- User mentions `radionmodel`, `model-alpha`, `ma-...` API keys, `cleaned_v12`, or `lyuboss modal`
- User asks "is the deployment up?" / "what's the state of model alpha?" — see **Deployment State Verification** below
- User asks for a security review of the Model Alpha stack — see `references/security-audit-2026-07.md`
- User asks about the "free-only" or "remove x402" migration — see **Migration notes** below
- **Do NOT load** for fine-tuning Qwen models generally — that's covered by `fine-tuning-with-trl` / `unsloth` / `qwen-finetune-*` skills. Model Alpha is the *deployed product*, not the training pipeline.

## Style preference for this skill

Lyubo asks for **high-level overviews by default**. When answering "what is / what's the state of / is X up?", lead with a tight 3–6 line summary, then offer to expand. Do not pre-pour every endpoint, rate-limit, and security caveat into the first reply. Watch for "So high level" / "high level" as a follow-up — that means a previous answer was too long. Cut harder.

---

## Quick start (load this skill, then run these 4 commands)

```bash
# 1. Install the CLI (one-time) — also installs the bundled JS call-graph tool
bash scripts/bootstrap.sh

# 2. Confirm reachability
model_alpha_cli health
model_alpha_cli models

# 3a. NO-AUTH path (anonymous): audit any contract with no API key
model_alpha_cli audit-functions --contract ./path/to/Contract.sol

# 3b. AUTH path: register, login, mint a key, then audit
model_alpha_cli register --email you@x.com --password "YourP@ss123!" --invite INVITE-XXXXXXXXXXXXXXXX
model_alpha_cli login --email you@x.com --password "YourP@ss123!" --save-creds
model_alpha_cli keys create --name "my-key" --save-key
model_alpha_cli audit --contract ./path/to/Contract.sol   # default: per-function, SFT-aligned
```

That's the whole user-facing flow. Everything below is detail.

**The `--functions` audit (default) uses the same algorithm as training:**
1. Bundled JS extracts each function + its call graph (`solidity-graph/get_function_graph.js`, called directly from the CLI via `node -e`)
2. CLI's inline `build_sft_input()` helper reformats each into the SFT shape:
   ```
   ## Contract: <name>
   ## Function: <func>

   ### Source Code
   ```solidity
   <source>
   ```

   ### Called Functions (call graph context)
   <callees>
   ```
3. Each function is POSTed to `/v1/chat/completions` (with API key) or
   `/v1/audit-anon` (anonymous, per-IP rate limited)

---

## Live deployment state (verified 2026-07-16)

> **Always re-verify before quoting endpoints** — Modal apps can be redeployed, deleted, or replaced. The numbers below are a snapshot, not a contract. See **Deployment State Verification** for the probe script.

| App ID | Created | State | Modal URL |
|---|---|---|---|
| `ap-h8S5oL8q6546mmzF4mmXLj` | 2026-07-07 | deployed | `https://lyuboss--model-alpha-api-{label}.modal.run` (legacy) |
| `ap-1uhT4FhIHmLkuEROuVOWF5` | 2026-07-14 | **deployed, serving** | `https://lyuboss--model-alpha-portal-serve.modal.run` |
| `ap-lMhBf9RUlGlfGfAskWNNMe` | 2026-07-16 | **deployed, GPU-warm** | `https://lyuboss--model-alpha-vllm-serve.modal.run` |

**Live and serving (verified 2026-07-16, real audit completed):**
- `https://lyuboss--model-alpha-portal-serve.modal.run` — hardened FastAPI portal (auth + admin + proxy + usage). 1 task running. **This is the only URL end-users need.**
- `https://lyuboss--model-alpha-vllm-serve.modal.run` — fresh vLLM server (X-Internal-Token auth, no legacy auth handshake). 1 task running.
- `https://lyuboss--model-alpha-api-model-alpha-auth.modal.run` — legacy auth (separate Modal app, from `model_alpha_api.py`)
- `https://lyuboss--model-alpha-api-model-alpha-inference.modal.run` — legacy vLLM inference (still deployed)

**x402 Modal app status:**
- `ap-lPRy7Xpwa7bA73i9D9Mu8r` — `model-alpha-x402` — **stopped 2026-07-14** (state=`stopped`, not deleted; can be revived by re-deploying)

**Dead URLs (do NOT use):**
- `https://lyuboss--model-alpha-inference.modal.run` — gone (or aliases to legacy)
- `https://lyuboss--model-alpha-vllm-serve.modal.run` — **REVIVED 2026-07-16** as the new auth-token-protected vLLM
- `https://lyuboss--model-alpha-portal.modal.run` — gone (different from current)
- `https://lyuboss--model-alpha-sglang-serve.modal.run` — gone
- `https://lyuboss--model-alpha-llamacpp-serve.modal.run` — gone
- `https://lyuboss--model-alpha-x402.modal.run` — **stopped** (was retired 2026-07-14)
- `https://lyuboss--model-alpha-auth.modal.run` — **superseded** by the new portal

**There is no `radionmodel.com`.** It does not appear in any file, config, deployment, or session history. If the user mentions it, do not chase DNS / whois / domain speculation — confirm it doesn't exist, point to the Modal URLs, and move on.

---

## Architecture (current, post-migration)

```
User ──► Portal (FastAPI, hardened, Modal) ──► vLLM (separate Modal app)
              │                                       ▲
              │                                       │
              │   auth (JWT)                          │
              ├─► admin (invite, users, limits)       │
              ├─► keys (api_keys table)               │
              ├─► usage (logs + stats)                │
              └─► /v1/chat/completions ──proxy─────────┘
                 (X-Internal-Token shared secret)
```

**Three Modal apps:**
1. `model-alpha-portal` (`ap-1uhT4FhIHmLkuEROuVOWF5`) — auth + admin + proxy + usage. **What users hit.**
2. `model-alpha-vllm` (`ap-lMhBf9RUlGlfGfAskWNNMe`) — vLLM serving the GGUF. Accepts only `X-Internal-Token` from the portal. No public API key auth, no x402.
3. `model-alpha-api` (`ap-h8S5oL8q6546mmzF4mmXLj`) — legacy combined auth+inference (still deployed, separate Modal app). Superseded by #1+#2 but kept for backward compat.

Source lives at `~/Desktop/web3-vuln-dataset/`:
- `model_alpha_api.py` — legacy combined auth+inference (still deployed, separate Modal app `model-alpha-api`)
- `model-alpha-portal/` — FastAPI portal source (this is what `model-alpha-portal-serve.modal.run` is built from). Includes `deploy_modal.py` (portal) and `deploy_vllm.py` (vLLM)
- `web3-vuln-dataset-secfix/` — hardened sandbox copy where audits live; this is what gets deployed

---

## Bundled CLI (`scripts/model_alpha_cli.py`)

This is the **primary** interface. Don't reach for `curl` unless debugging.

### Install

```bash
bash scripts/bootstrap.sh
# Creates ~/.local/bin/model_alpha_cli symlinked to scripts/model_alpha_cli.py
# Creates ~/.model-alpha/ for credentials
```

### Command reference

```
model_alpha_cli [--url URL] <command> [options]
```

| Command | What it does |
|---|---|
| `health` | Liveness check |
| `models` | List available models (OpenAI-compat shape) |
| `register --email E --password P --invite CODE` | Create a user account |
| `login --email E --password P [--save-creds]` | Get a JWT (6h expiry) |
| `invite --max-uses N [--jwt T]` | (admin) mint an invite code |
| `users [--jwt T]` | (admin) list all users |
| `limits --user-id ID [--rpm N] [--daily N] [--conc N] [--active 1\|0] [--jwt T]` | (admin) update a user's limits |
| `quota [--api-key K]` | Verify an API key works |
| `keys create --name N [--save-key] [--jwt T]` | Create a new API key |
| `keys list [--jwt T]` | List your API keys |
| `audit --contract FILE.sol OR --stdin [--question Q] [--max-tokens N] [--temperature T] [--api-key K] [--json] [--anon] [--whole-contract]` | Audit a Solidity contract. Default: per-function SFT-aligned. `--anon` for no-auth. `--whole-contract` for legacy single-prompt mode. |
| `audit-functions --contract FILE.sol` | Convenience: `audit --functions --anon` (per-function, no auth) |
| `audit-limits` | Show the per-IP limits on the anonymous endpoint |

### Environment variables

| Var | Used for |
|---|---|
| `MODEL_ALPHA_URL` | Portal base URL (default: live URL above) |
| `MODEL_ALPHA_KEY` | API key (`ma-…`); takes precedence over `--api-key` |
| `MODEL_ALPHA_JWT` | Admin/user JWT for admin commands; takes precedence over `--jwt` |

### Credential files

| Path | Format | Mode |
|---|---|---|
| `~/.model-alpha/key` | API key plaintext | 0600 |
| `~/.model-alpha/jwt` | JWT plaintext | 0600 |

Use `--save-key` / `--save-creds` to write them automatically.

### Common flows

```bash
# Register
python3 scripts/model_alpha_cli.py register --email you@x.com --password "P@ss123!" --invite INVITE-XXXXXXXXXXXXXXXX

# Login (saves JWT to ~/.model-alpha/jwt)
python3 scripts/model_alpha_cli.py login --email you@x.com --password "P@ss123!" --save-creds

# Mint an API key
python3 scripts/model_alpha_cli.py keys create --name "my-key" --save-key

# Audit a contract (default: per-function, SFT-aligned, anonymous)
python3 scripts/model_alpha_cli.py audit-functions --contract ./path/to/Contract.sol

# Pipe from stdin
cat Contract.sol | python3 scripts/model_alpha_cli.py audit --stdin
```

The CLI uses **only Python stdlib** — `urllib`, `argparse`, `subprocess`, `tempfile`, `pathlib`. No `pip install` needed. It shells out to the bundled JS tool via `node -e`.

---

## Endpoints (the new portal — current live surface)

Base: `https://lyuboss--model-alpha-portal-serve.modal.run`

| Method | Path | Auth | Purpose |
|---|---|---|---|
| `GET` | `/` | none | HTML dashboard |
| `GET` | `/health` | none | `{"status":"healthy"}` |
| `GET` | `/v1/models` | none | Lists `model-alpha` (OpenAI-compat) |
| `POST` | `/register` | invite code | `{email, password, invite_code}` → user_id |
| `POST` | `/login` | none | `{email, password}` → JWT (6h, HS256) |
| `GET` | `/keys` | JWT | List user's API keys (prefixed `ma-…`) |
| `POST` | `/keys` | JWT | Create new API key (returns plaintext once) |
| `DELETE` | `/keys/{key_id}` | JWT | Revoke key |
| `POST` | `/v1/chat/completions` | API key (Bearer) | Proxy to vLLM (OpenAI-compat shape) |
| `POST` | `/v1/audit-anon` | **none** | Anonymous audit (SFT-aligned per-function shape, per-IP rate limited) |
| `GET` | `/v1/audit-anon/limits` | none | Show per-IP limits for the anonymous endpoint |
| `GET` | `/usage` | JWT | Per-user stats over last N days |
| `GET` | `/usage/logs` | JWT | Paginated per-user log rows |
| `POST` | `/admin/invite` | admin JWT | Mint new invite code |
| `GET` | `/admin/users` | admin JWT | List all users |
| `PUT` | `/admin/users/{id}/limits` | admin JWT | Update rpm/daily/concurrent |
| `GET` | `/admin/logs` | admin JWT | All usage logs (paginated) |

**Token transport:** Bearer header (`Authorization: Bearer ma-…`). Old query-string fallback (`?api_key=…`) is gone.

**Anonymous endpoint (`/v1/audit-anon`):** accepts `{contract, function, source, calls}` and forwards to vLLM with X-Internal-Token. Default per-IP limits: 3 RPM, 10k daily tokens, 1 concurrent. Override with env vars `ANON_RPM`, `ANON_DAILY_TOKENS`, `ANON_MAX_CONCURRENT`.

---

## Rate limits (free-only model)

Defaults baked into `config.py`; per-user overrides via `PUT /admin/users/{id}/limits`.

| Limit | Default | Env var |
|---|---|---|
| RPM per user | 6 | `RPM_LIMIT` |
| Daily tokens per user | 30,000 | `DAILY_TOKEN_LIMIT` |
| Concurrent requests per user | 1 | `MAX_CONCURRENT` |
| Active keys per user | 10 | `MAX_KEYS_PER_USER` |
| Key-create per user / hour | 20 | `KEY_CREATE_PER_HOUR` |
| Register per IP / hour | 3 | `REGISTER_PER_IP_PER_HOUR` |
| Login per IP / hour | 20 | `LOGIN_PER_IP_PER_HOUR` |
| Max request body | 100 KB | `MAX_REQUEST_BODY_BYTES` |
| Password length | 8–72 (bcrypt 72-byte limit) | `MIN/MAX_PASSWORD_LEN` |
| Usage log retention | 30 days | `USAGE_LOG_RETENTION_DAYS` |

429 returns `{error: {message, type: rate_limit_error}}`.

---

## API reference (for direct REST use, non-CLI)

If you can't run the CLI (sandboxed env, scripted test), here's the bare minimum:

```bash
# Login
JWT=$(curl -s -X POST "$MODEL_ALPHA_URL/login" \
  -H "Content-Type: application/json" \
  -d '{"email":"...","password":"..."}' | jq -r .access_token)

# Mint API key
KEY=$(curl -s -X POST "$MODEL_ALPHA_URL/keys" \
  -H "Authorization: Bearer $JWT" \
  -H "Content-Type: application/json" \
  -d '{"name":"my-key"}' | jq -r .key)

# Audit
curl -s "$MODEL_ALPHA_URL/v1/chat/completions" \
  -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"model-alpha","messages":[{"role":"system","content":"You are a senior Solidity security auditor. End with Verdict: VULNERABLE or Verdict: SAFE."},{"role":"user","content":"<CONTRACT>"}],"max_tokens":1024,"temperature":0.1}'
```

---

## Pitfalls / known issues

1. **No `radionmodel.com` exists.** Do not investigate or speculate. If mentioned, confirm absence and redirect to Modal URLs.
2. **vLLM container cold-start takes ~30-60s** if scaled to zero. The portal works immediately, but the first audit call after idle may take a minute for the GGUF to load onto GPU.
3. **vLLM auth is `X-Internal-Token` only.** The portal proxy adds this header; end users never see the token. Direct vLLM calls from outside the portal get 401.
4. **Old-style API key transport (Bearer) works; query-string transport is gone.** Old skill recipes with `?api_key=…` no longer work — must use `Authorization: Bearer ma-…` header.
5. **In-process rate limiter.** `RateLimiter._concurrent` is a per-container dict. With Modal's multi-worker concurrency, a user gets N× documented limits. Acceptable for free-tier demo; would need Modal Dict / Redis for production hardening.
6. **Invite codes are 96 bits** (`INVITE-XXXXXXXXXXXX` = 12 hex). Brute-forceable in theory but per-IP rate-limited (3/h) on `/register`.
7. **Daily usage data persists in SQLite on Modal volume** `model-alpha-portal-data`. 30-day auto-sweep.
8. **All hardening verified:** 171 passed + 1 pre-existing xfail (`test_log_request_with_store_body_still_scrubs_secrets`, unrelated to anon work) in `tests/`; live smoke against the URL passes 14/14 checks. Full audit at `references/security-audit-2026-07.md`.

## Pitfalls — Modal deployment (verified 2026-07-16)

1. **`.add_local_dir` doesn't trigger an image rebuild when source files change.** `modal deploy deploy_modal.py` mounts the directory but uses a cached image. To pick up new/renamed files (e.g. a new `app/routes/anon.py`), `modal deploy` must rebuild — which it usually does on first invocation per session, but if you add a route and `modal deploy` reports "no changes," force a noop-edit to `deploy_modal.py` or run `modal deploy --no-cache`.
2. **`Modal.Dict.from_name` vs. SQLite on a Modal Volume** — for free-tier single-tenant auth + quota, SQLite on a volume is fine; do NOT reach for Modal Dict unless you specifically need cross-container atomic counters. The complications of cross-container rate-limiting (each container has its own `_concurrent` dict, giving users N× the documented limit) only matter when users complain about it.
3. **The portal-vLLM hop uses `X-Internal-Token` (shared secret in Modal secret).** The vLLM endpoint rejects any request without this header — by design, so anyone who guesses the vLLM URL directly still gets 401. Do not skip this header, and never put `INTERNAL_TOKEN` in any URL or log.
4. **Lyubo's workspace apps live under the `lyuboss--*` Modal URL prefix.** All current apps share this. New Modal apps in the same workspace get the same prefix automatically; you don't choose it.
5. **Per-IP rate limit on `/v1/audit-anon` keyed by SHA-256(IP).** The IP hash is the only thing stored in the rate-limiter bucket AND in `usage_logs.user_id` (as `anon:<16hex>` prefix). Don't log raw IPs anywhere — they're already PII; double-anonymization is fine.
6. **vLLM container cold-start time is dominated by GGUF load.** On `L40S` it's 30–60s. If a smoke test fails with 504, just sleep 60 and retry — don't change application code.

## Pitfalls — test suite (verified 2026-07-16)

These will cost you an hour each if you hit them cold:

1. **`monkeypatch.setenv` does not reach already-imported module constants.** If `app.config.LOG_FILE` was imported at module load with `os.getenv("LOG_FILE")`, a per-test `monkeypatch.setenv("LOG_FILE", ...)` will not change what the runtime reads. Two options:
   - (best for shared state) Add an autouse fixture in `conftest.py` that **truncates the shared log path** before each test (`if os.path.exists(LOG_FILE): os.unlink(LOG_FILE)`).
   - (best for per-test isolation) Read env vars at call time inside the function that opens the file — `log_path = os.environ.get("LOG_FILE", DEFAULT)` inside `_write_log()`.
2. **`TestClient` `request.client.host` is `"testclient"`** unless you set `X-Forwarded-For`. Anonymous-IP rate-limited tests that use `TestClient` will share the same bucket — use a fresh RFC 5737 IP per test (`198.51.100.x` / `203.0.113.x` / `192.0.2.x`) to avoid order-dependent failures.
3. **Pyright false positives on `for x in body` after `isinstance(body, list)`.** The narrowing doesn't propagate into the loop body. Workaround: bind to a local var `xs = body` and re-check `isinstance(x, dict)` inside the loop, or use explicit cast/`# type: ignore`.
4. **`test_iter4_logging.py::test_log_request_writes_jsonl`** reads the *first* line of the shared LOG_FILE and expects `/v1/chat/completions`. If a new test writes to that file first, this test fails. Fix #1 (truncate in autouse) also fixes this.
5. **`modal app logs` requires running app, not `--since` flag** in older client versions. Use `modal app logs <app-id>` (no flags) and pipe to `head`/`tail` if you need a window.

## Style preference: anonymous use vs. registration

The CLI defaults to `--anon` (no auth) for `audit-functions` — a deliberate choice to lower the entry bar. Users can register for a `ma-...` key (6 RPM, 30K daily tokens) when they need higher limits.

When asked to add a new model endpoint, default to:
- **Anonymous first** (`/v1/audit-anon` shape: `{contract, function, source, calls}` + per-IP rate limit)
- **Registered as upgrade** (`/v1/chat/completions` with `Bearer ma-...` for higher limits)

unless the endpoint requires user identity (billing, history, etc.).

## Style preference: inference prompt format MUST match SFT

The fine-tune data (`sft_final.jsonl`) uses:

```
"instruction": "Analyze this smart contract function for potential vulnerabilities."

"input": "## Contract: <name>\n## Function: <func>\n\n### Source Code\n```solidity\n<source>\n```\n\n### Called Functions (call graph context)\n<callees or '(no callees found)'>"
```

**The CLI's `--functions` mode uses this exact shape.** When adding a new audit endpoint or tool, do not "improve" the prompt format unless you've re-trained the model. Mismatched format = the model reverts to its base behavior, which produces lower-quality audit results.

Concrete: the call-graph section header is literally `### Called Functions (call graph context)` — including the trailing `(call graph context)` qualifier. The model expects this exact wording.

If you change the format, you change the data distribution, and the fine-tune no longer matches inference. The fix is to retrain, not to "fix" the prompt in the CLI.

See `references/sft-format.md` for full details.

---

## Deployment State Verification

When the user asks "is X up?" / "what's deployed?" / "is model alpha working?", run this three-step probe:

### Step 1 — list apps
```bash
cd ~/Desktop/web3-vuln-dataset && modal app list
```
Output is a table of App IDs, state, and task count. `deployed` + `0 tasks` means scaled to zero but live. `deployed` + `>0 tasks` means actively serving. Missing apps = gone.

### Step 2 — probe documented URLs (use the bundled script)
```bash
bash scripts/probe_deployment.sh
```

Or by hand:
```bash
URLS=(
  "portal health|https://lyuboss--model-alpha-portal-serve.modal.run/health"
  "portal root|https://lyuboss--model-alpha-portal-serve.modal.run/"
  "portal v1/models|https://lyuboss--model-alpha-portal-serve.modal.run/v1/models"
  "vllm health|https://lyuboss--model-alpha-vllm-serve.modal.run/health"
  "auth legacy|https://lyuboss--model-alpha-api-model-alpha-auth.modal.run/health"
  "inference legacy|https://lyuboss--model-alpha-api-model-alpha-inference.modal.run/v1/models"
)
for entry in "${URLS[@]}"; do
  IFS='|' read -r label url <<< "$entry"
  printf "%-22s" "$label"
  curl -s -o /tmp/resp.txt -w "HTTP %{http_code} | %{size_download}B | %{time_total}s\n" --max-time 10 "$url"
  head -c 150 /tmp/resp.txt; echo
done
```

Interpret:
- `200` + `{"status":"healthy"}` → live
- `404` + `modal-http: invalid function call` → dead, app removed
- `000` / 10s timeout → app scaled to zero or cold; retry
- `503 Service Unavailable` → cold-start

### Step 3 — cross-reference with source
URL names live in `model-alpha-portal/deploy_modal.py`, `model-alpha-portal/deploy_vllm.py`, `model_alpha_api.py`, and Modal secret `model-alpha-portal-secrets` (which contains `VLLM_ENDPOINT`).

### Step 4 — summarize
**Always lead with a 3–6 line tight summary** (per the style preference above), then offer to expand.

---

## See also

- `references/security-audit-2026-07.md` — full audit from 2026-07-13 (153 tests)
- `references/deployment-state-2026-07.md` — current modal-app snapshot + URL inventory
- `references/sft-format.md` — exact SFT training format the CLI mirrors (canonical reference; do not deviate)
- `references/modal-and-test-gotchas.md` — Modal deployment + pytest fixture patterns learned this session
- `references/2026-07-16-anonymous-endpoint.md` — session note on `/v1/audit-anon` rollout
- `scripts/model_alpha_cli.py` — bundled user-facing CLI (stdlib only)
- `solidity-graph/get_function_graph.js` — solidity-parser-based call-graph extractor (called directly from the CLI via `node -e`)
- `scripts/bootstrap.sh` — installs the CLI to `~/.local/bin`
- `scripts/probe_deployment.sh` — re-runnable health-check probe
- `~/Desktop/web3-vuln-dataset/` — all source code; changes to model-alpha deployment live here
- `~/Desktop/web3-vuln-dataset-secfix/` — hardened sandbox (post-audit); test suite lives here
- Sister skills that were absorbed into this umbrella (delete them when you find them in `skills_list`): `model-alpha-register`, `model-alpha-chat`, `model-alpha-quota`, `model-alpha-admin`
