# model-alpha-skill

A free, self-contained skill for calling [Model Alpha](https://github.com/LyuboslavLyubenov/model-alpha-skill) — a fine-tuned AI for Solidity smart-contract security audits.

## What this is

Model Alpha is a fine-tuned Qwen3-8B model that finds vulnerabilities in Solidity contracts. It's served as a public, **no-registration API** — anyone can POST a function and get back a vulnerability analysis.

This repo is the **client-side skill** — it bundles everything you need to call the API:

```
model-alpha-skill/
├── SKILL.md                           ← how to use this skill (AI agents / humans)
├── README.md                          ← this file
├── solidity-graph/
│   ├── get_function_graph.js          ← THE .js tool (extracts functions + call graphs)
│   ├── package.json
│   └── package-lock.json
├── scripts/
│   ├── model_alpha_cli.py             ← user-facing CLI
│   ├── bootstrap.sh                   ← installs the CLI to ~/.local/bin
│   └── probe_deployment.sh            ← health probe for the live API
└── references/                        ← background docs (audit history, deployment state)
```

## Quick start (60 seconds)

```bash
# 1. Install the CLI
bash scripts/bootstrap.sh

# 2. Try it — no API key, no registration
model_alpha_cli audit-functions --contract ./path/to/Contract.sol
```

That's the whole user-facing flow. The CLI:
1. Parses the contract with the bundled JS tool
2. Extracts each function + its call graph
3. Posts each function to the live API in the same format the model was fine-tuned on
4. Prints the verdict for each function

## How it works (60-second version)

```
your machine                  Modal (where the model runs)
─────────────                 ──────────────────────────────
                             
model_alpha_cli   ────②────► Portal (FastAPI)
                                  │  ③ rate-limit (per-IP)
                                  │     auth (X-Internal-Token)
                                  ▼
                              vLLM (L40S GPU)
                                  │  ④ fine-tuned Qwen3-8B
                                  ▼
your machine ◄──── ⑤ verdict ── audit response
```

1. CLI shells out to `get_function_graph.js` to parse the contract
2. CLI POSTs each function (in SFT format) to `https://lyuboss--model-alpha-portal-serve.modal.run/v1/audit-anon`
3. Portal checks rate limit (3/min/IP, 10k tokens/day/IP — no auth)
4. Portal forwards to vLLM with `X-Internal-Token` header (defense-in-depth)
5. vLLM returns the model's analysis

**No registration, no API key, no payment. Free for everyone.**

## Anonymous limits (per IP)

| Limit | Default |
|---|---|
| Requests per minute | 3 |
| Tokens per day | 10,000 |
| Concurrent requests | 1 |

Want higher limits? Register at the same portal — get a `ma-...` API key with 6 RPM / 30k tokens/day.

## Requirements

- Python 3.8+ (stdlib only — no pip install)
- Node.js + npm (for the JS call-graph tool, installed on first run)

```bash
# Install Node.js if you don't have it
# https://nodejs.org

# Or on Ubuntu/Debian
sudo apt install nodejs npm
```

## Use as a Claude/Hermes skill

This repo is also a self-contained skill. Copy the `model-alpha-api/` folder to `~/.hermes/skills/model-alpha/` and any Hermes/Claude agent will load it automatically. The agent gets:

- `SKILL.md` — operating manual
- `scripts/model_alpha_cli.py` — runnable CLI
- `scripts/bootstrap.sh` — installer
- `solidity-graph/get_function_graph.js` — bundled JS tool

The skill teaches the agent how to:
- Check if the deployment is alive (`scripts/probe_deployment.sh`)
- Register a user / mint API keys
- Audit a contract anonymously
- Audit a contract with an API key

## API reference

The portal exposes a standard REST API at `https://lyuboss--model-alpha-portal-serve.modal.run`.

### Anonymous audit (no auth)

```bash
curl -X POST "$URL/v1/audit-anon" \
  -H "Content-Type: application/json" \
  -d '{
    "contract": "Vault",
    "function": "withdraw(uint256)",
    "source": "function withdraw(uint256 a) external { balances[msg.sender] -= a; }",
    "calls": []
  }'
```

Returns OpenAI-shaped response with `choices[0].message.content` containing the audit.

### Authenticated audit (with API key)

```bash
curl -X POST "$URL/v1/chat/completions" \
  -H "Authorization: Bearer ma-YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "model-alpha",
    "messages": [{"role": "user", "content": "Analyze this smart contract function...\n\n## Contract: ...\n## Function: ..."}]
  }'
```

See `references/deployment-state-2026-07.md` for the full endpoint inventory.

## What "the same algorithm as training" means

The model was fine-tuned on per-function data with this exact input shape:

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

This CLI extracts each function from a contract and posts them in that exact format. The model gets exactly the input shape it was trained on, so you get the highest-fidelity outputs.

## Security

- Portal is HTTPS-only with HSTS, CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy
- API keys are bcrypt-hashed (12 rounds)
- Body cap is 100 KB at the middleware layer
- vLLM rejects anything without `X-Internal-Token` (even if you find its URL)
- Logs are scrubbed — no API keys, no IP addresses (only sha256 prefix)
- 153-test local suite + 14-check live smoke

See `references/security-audit-2026-07.md` for the full audit.

## License

MIT
