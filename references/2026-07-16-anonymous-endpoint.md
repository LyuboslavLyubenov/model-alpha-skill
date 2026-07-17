# Session note — 2026-07-16: `/v1/audit-anon` shipped

## What shipped

A new anonymous audit endpoint that lets any user audit a Solidity function with no registration, no API key, and no invite code. Per-IP rate limited.

```
POST /v1/audit-anon
{
  "contract": "Vault",
  "function": "withdraw(uint256)",
  "source": "function withdraw(uint256 a) external { ... }",
  "calls": ["balanceOf", "transfer"]
}
```

Returns an OpenAI-shaped chat completion from model-alpha, with **2–3 second response time after the first call** (depends on vLLM warm state).

## Why

Lyubo asked: *"I want people to be able to use it for free without registering."* Two constraints:

1. No friction for casual testers.
2. SFT prompt format must be preserved — the inference prompt the model was fine-tuned on is shaped `## Contract: … ## Function: … ### Source Code … ### Called Functions (call graph context) …`, and any deviation downgrades the model's audit quality.

Solution shipped:
- `POST /v1/audit-anon` on the portal
- `model_alpha_cli audit-functions` (and `audit --anon`) drives it
- Bound by `_read_anon_limits()` (env vars `ANON_RPM=3`, `ANON_DAILY_TOKENS=10000`, `ANON_MAX_CONCURRENT=1`)
- IP is SHA-256-hashed before any logging or limiter bucket — no plaintext IP is stored

## What changed in the codebase

### Production portal (`model-alpha-portal/`)

| File | Change |
|---|---|
| `app/routes/anon.py` (new) | The endpoint. ~230 lines including docstrings. |
| `app/routes/__init__.py` | (no change — `anon.py` auto-imported) |
| `app/main.py` | `from app.routes import auth, keys, proxy, usage, admin, anon` + `app.include_router(anon.router, …)` |
| `tests/test_iterR6_anon.py` (new, 19 tests) | Validates: auth-free, validation, rate limit, upstream error translation, body cap, X-Forwarded-For, IP hashing, log scrubbing, SFT-shape payload. |

### Skill bundle (`~/.hermes/skills/model-alpha/model-alpha-api/`)

| File | Change |
|---|---|
| `scripts/solidity-graph/get_function_graph.js` (new) | Bundled copy of `~/Desktop/web3-vuln-dataset/spikes/001-function-graph-runner/get_function_graph.js` |
| `scripts/solidity-graph/package.json` (new) | Declares `@solidity-parser/parser` dep; auto-installs on first run |
| `scripts/solidity_graph.py` (new) | Python wrapper. ~150 lines. Calls JS via `subprocess` + JSON roundtrip; auto-runs `npm install` if `node_modules/` missing. |
| `scripts/model_alpha_cli.py` | New `audit` flags: `--functions` (default; SFT-aligned per-function), `--whole-contract` (legacy), `--anon` (no auth). New subcommands `audit-functions`, `audit-limits`. |
| `SKILL.md` | Quickstart revised to show anonymous-first flow. New pitfalls section for Modal + tests. |

## What didn't ship this round

- **Authenticated per-function audit endpoint.** Currently if you want SFT-aligned per-function audit AND an API key, you use `model_alpha_cli audit --contract ... --api-key ma-...` (uses `/v1/chat/completions` with a manually constructed SFT user message). This works but isn't formalized as an endpoint. Could add `/v1/audit` returning the same shape as `/v1/audit-anon` but authenticated.
- **Per-IP quota introspection endpoint** (`/v1/audit-anon/quota`). Currently users see a 429 and don't know their limits. Could add later.
- **`POST /v1/audit-anon` from a browser.** CORS is `*` on this endpoint by current config, so it works cross-origin; documentation is missing.

## What surprised me

1. The bundled JS tool exports `analyzeSolidityContract()` cleanly — a 1-line `require()` from Python via `subprocess` is enough.
2. The fine-tune data uses `### Called Functions (call graph context)` literally — including the `(call graph context)` parenthetical. I almost shortened it to `### Callers` and would have silently downgraded every future audit result.
3. `IP forwarding via X-Forwarded-For` is the only thing distinguishing TestClient tests that share an IP bucket.
4. Model-alpha returns `Verdict: SAFE` for `Payment.sol`'s two functions. Both have slither-disable-next-line arbitrary-send-erc20 comments that the model flags but ultimately defends as safe (validated inputs). This is correct behavior — the comment is in fact intentional.

## Followups (queued, not done)

| # | What | Why |
|---|---|---|
| 1 | `/v1/audit` authenticated variant | Authenticated users want the SFT-aligned audit too, not just anon users |
| 2 | Self-DoS guard on `/v1/audit-anon` | A bad actor could exhaust IP-bucket budgets, but rate limit already handles that |
| 3 | Per-IP `usage.jsonl` aggregation | Currently every anonymous call adds one row — useful for stats but noisy |

## Re-test checklist

After any change to `app/routes/anon.py` or `scripts/solidity_graph.py`:

1. `pytest tests/test_iterR6_anon.py -v` — should be 19 passed
2. `model_alpha_cli audit-functions --contract tests/fixtures/Payment.sol` — should produce per-function analysis
3. `curl https://lyuboss--model-alpha-portal-serve.modal.run/v1/audit-anon/limits` — should return `{"rpm": 3, "daily_tokens": 10000, ...}`
4. Hit `/v1/audit-anon` 4× in 60 seconds — 4th should be `429`.

## Files touched (CLI + skill side)

```
.claude/.../model_alpha_cli.py
.claude/.../scripts/solidity_graph.py
.claude/.../solidity-graph/get_function_graph.js
.claude/.../solidity-graph/package.json
.claude/.../SKILL.md
```

## Endpoints added

| Method | Path | Auth |
|---|---|---|
| POST | `/v1/audit-anon` | none |
| GET | `/v1/audit-anon/limits` | none |

## CLI subcommands added

- `model_alpha_cli audit --anon` — same as `audit-functions` with options
- `model_alpha_cli audit-functions --contract FILE.sol` — convenience alias
- `model_alpha_cli audit-limits` — show current anon limits
