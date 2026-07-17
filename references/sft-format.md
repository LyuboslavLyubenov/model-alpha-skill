# SFT Training Format — Model Alpha

The inference prompt format **must** match the SFT training format exactly. Mismatched format = the model reverts to its base behavior, producing lower-quality audits.

Source of truth: `~/Desktop/web3-vuln-dataset/sft_final.jsonl` (2,616 samples).

## Top-level shape per sample

```
{
  "instruction": "Analyze this smart contract function for potential vulnerabilities.",
  "input": "## Contract: <name>\n## Function: <f>\n\n### Source Code\n```solidity\n<source>```\n\n### Called Functions (call graph context)\n<callees or '(no callees found)'>",
  "output": "<analysis text>",
  "metadata": {"contract": ..., "function": ..., "vuln_type": ..., "severity": ..., "verdict": ...}
}
```

## Required literal strings

These exact words are part of the prompt contract:

| Literal text | Why it matters |
|---|---|
| `## Contract: ` (space, name) | Header that opens the input |
| `## Function: ` (space, name) | Header for the function under review |
| `### Source Code` | Exact heading — no variants (`### Source code`, `### Code`, `## Source`) |
| ` ```solidity ` (three backticks, language id) | Code fence opening |
| `### Called Functions (call graph context)` | **Including the parenthetical qualifier.** The model expects this exact wording. |
| `(no callees found)` | Sentinel for empty call graph — keep it literal, don't substitute "none" or empty string |

## Sample training records (from sft_final.jsonl)

```
## Contract: sherlock_20240824---final---sentiment-v2-audit-report_2024_08
## Function: setOracle()

### Source Code
```solidity
    function setOracle(address asset, address oracle) external onlyOwner {
        oracleFor[asset] = oracle;

        emit OracleSet(asset, oracle);
    }
```

### Called Functions (call graph context)
(no callees found)
```

Output (the model is trained to produce analysis like this):

```
The vulnerability lies in the line `oracleFor[asset] = oracle;`. This function allows the owner to arbitrarily overwrite the oracle address for any asset without any validation. An attacker who compromises the owner account, or a malicious owner, can set the oracle to a contract they control. In a c...
```

## How the CLI mirrors this

`scripts/solidity_graph.py` → `scripts/model_alpha_cli.py` (functions `build_sft_input` and `build_sft_instruction`).

The Python wrapper:
1. Calls `scripts/solidity-graph/get_function_graph.js` via `node` subprocess.
2. Receives per-function data with `source` and `calls` (structured: `[{type, library?, target?, method, parameters, source, calls}]`).
3. Re-emits it as the exact SFT input shape, including:
   - `(no callees found)` sentinel when `calls` is empty
   - `- <type>: <name>(<params>)` lines per call when non-empty

The CLI's `--functions` / `--anon` modes POST each function to:
- `/v1/audit-anon` (no auth): sends `{contract, function, source, calls}`. The portal rebuilds the SFT input on its side (`build_sft_input` in `app/routes/anon.py`).
- `/v1/chat/completions` (with API key): sends `messages[].content` pre-built as `instruction + "\n\n" + input`. JWT-auth path — the portal trusts the format.

## What to NEVER change

- **Heading wording.** Any drift (`### Function Call Graph`, `### Callers`, even adding punctuation to `### Source Code`) corrupts the token sequence that the model expects.
- **Code-fence language.** Must be `` ```solidity `` — never `` ```Solidity `` (case-sensitive) or `` ```sol ``.
- **Empty-call-graph sentinel.** `(no callees found)` is part of the data distribution. Don't change to `(none)`, `[]`, or leave blank.

## What to change IF you must

Retrain. Update `~/Desktop/web3-vuln-dataset/sft_final.jsonl`, re-run training (see `TRAINING.md`), then update the Python builders here. The CLI/source builders are the canonical mirror — change them once and the inference clients track automatically.

## Verifying a match

```bash
# Compare exact SFT input from training data with what the CLI emits
python3 -c "
import json
with open('/home/llmbox/Desktop/web3-vuln-dataset/sft_final.jsonl') as f:
    sample = json.loads(f.readline())
print(sample['input'][:300])"

# Compare against the CLI's emitted form for the same contract
PYTHONPATH=~/.hermes/skills/model-alpha/model-alpha-api/scripts \
  python3 -c "
from solidity_graph import functions_for_audit
import sys; sys.path.insert(0, '/tmp')
import tempfile, textwrap
src = textwrap.dedent('''
    contract Test { function foo() external { x = 1; } }
''').strip()
with tempfile.NamedTemporaryFile(mode='w', suffix='.sol', delete=False) as f:
    f.write(src); path = f.name
for f in functions_for_audit(path):
    print(f['input'])
"
```

Diff the outputs. They must match character-for-character on all required literal strings.
