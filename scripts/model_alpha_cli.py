#!/usr/bin/env python3
"""
model_alpha_cli.py — User-facing CLI for the Model Alpha Solidity vulnerability API.

Free-only deployment (since 2026-07-13). No payments, no x402.

Setup:
  pip install requests
  export MODEL_ALPHA_URL=https://lyuboss--model-alpha-portal-serve.modal.run
  export MODEL_ALPHA_KEY=$(cat ~/.model-alpha/key)            # ma-...
  # or pass --api-key ma-... on each call

Commands:
  health                              GET /health
  models                              GET /v1/models (OpenAI-compat)
  register --email EMAIL --password P --invite CODE
                                       POST /register
  login --email EMAIL --password P    POST /login → JWT (also: --save-creds)
  invite --max-uses N                 POST /admin/invite  (admin only, JWT-auth)
  users                                GET /admin/users   (admin only)
  limits --user-id ID [--rpm N] [--daily N] [--conc N] [--active 1|0]
                                       PUT /admin/users/{id}/limits  (admin only)
  quota                                GET /v1/models  (lists + 200 means key valid)
  audit --contract PATH.sol            POST /v1/chat/completions (security audit)
  audit --contract PATH.sol --question "What about X?"
                                       POST with custom user prompt
  audit --stdin                        Read contract from stdin

Examples:
  # Register a user
  model_alpha_cli.py register --email me@x.com --password "TestP@ss123!" \
      --invite INVITE-XXXXXXXX

  # Login and save JWT for later
  model_alpha_cli.py login --email me@x.com --password "TestP@ss123!" --save-creds

  # Mint an API key (requires JWT)
  export MODEL_ALPHA_JWT=$(cat ~/.model-alpha/jwt)
  model_alpha_cli.py keys create --name "my-key"
  model_alpha_cli.py keys create --name "my-key" --save-key      # also writes ~/.model-alpha/key

  # Audit a contract
  model_alpha_cli.py audit --contract ./contracts/Vault.sol

  # Custom question
  model_alpha_cli.py audit --contract ./Vault.sol --question "any reentrancy?"

  # Pipe contract from stdin
  cat Vault.sol | model_alpha_cli.py audit --stdin
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional


DEFAULT_URL = "https://lyuboss--model-alpha-portal-serve.modal.run"
KEY_PATH = Path.home() / ".model-alpha" / "key"
JWT_PATH = Path.home() / ".model-alpha" / "jwt"


def get_url() -> str:
    return os.environ.get("MODEL_ALPHA_URL", DEFAULT_URL).rstrip("/")


def get_key(arg_key: Optional[str]) -> Optional[str]:
    if arg_key:
        return arg_key
    if os.environ.get("MODEL_ALPHA_KEY"):
        return os.environ["MODEL_ALPHA_KEY"]
    if KEY_PATH.exists():
        return KEY_PATH.read_text().strip()
    return None


def get_jwt(arg_jwt: Optional[str]) -> Optional[str]:
    if arg_jwt:
        return arg_jwt
    if os.environ.get("MODEL_ALPHA_JWT"):
        return os.environ["MODEL_ALPHA_JWT"]
    if JWT_PATH.exists():
        return JWT_PATH.read_text().strip()
    return None


def request(
    method: str,
    path: str,
    *,
    body: Optional[dict] = None,
    bearer: Optional[str] = None,
    raw_body: Optional[bytes] = None,
    timeout: int = 30,
) -> tuple[int, dict | bytes]:
    """Returns (status_code, parsed_json_or_bytes_if_not_json)."""
    url = get_url() + path
    headers = {}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    elif raw_body is not None:
        data = raw_body
        headers["Content-Type"] = "application/json"
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body_bytes = resp.read()
            try:
                return resp.status, json.loads(body_bytes)
            except json.JSONDecodeError:
                return resp.status, body_bytes
    except urllib.error.HTTPError as e:
        body_bytes = e.read()
        try:
            return e.code, json.loads(body_bytes)
        except json.JSONDecodeError:
            return e.code, body_bytes


def print_result(status: int, body) -> None:
    if isinstance(body, dict):
        print(json.dumps(body, indent=2, default=str))
    elif isinstance(body, bytes):
        print(body.decode(errors="replace"))
    else:
        print(body)
    if status >= 400:
        sys.exit(1)


def _extract_json_only(status: int, body) -> Optional[dict]:
    """Helper for callers that want only the JSON body, ignoring the HTTP N line."""
    if isinstance(body, dict):
        return body
    return None


def save_credential(token: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token)
    os.chmod(path, 0o600)
    print(f"saved to {path}")


# ── Subcommands ────────────────────────────────────────────────────────────


def cmd_health(args):
    status, body = request("GET", "/health")
    print(f"HTTP {status}")
    print_result(status, body)


def cmd_models(args):
    status, body = request("GET", "/v1/models")
    print(f"HTTP {status}")
    print_result(status, body)


def cmd_register(args):
    if not (8 <= len(args.password) <= 72):
        print("ERROR: password must be 8-72 characters (bcrypt limit)", file=sys.stderr)
        sys.exit(2)
    body = {
        "email": args.email,
        "password": args.password,
        "invite_code": args.invite,
    }
    status, resp = request("POST", "/register", body=body)
    print(f"HTTP {status}")
    print_result(status, resp)


def cmd_login(args):
    body = {"email": args.email, "password": args.password}
    status, resp = request("POST", "/login", body=body)
    print(f"HTTP {status}")
    print_result(status, resp)
    if status == 200 and isinstance(resp, dict) and "access_token" in resp:
        token = resp["access_token"]
        if args.save_creds:
            save_credential(token, JWT_PATH)
            print(f"\nJWT expires in 6 hours. To use it:")
            print(f"  export MODEL_ALPHA_JWT=$(cat {JWT_PATH})")


def cmd_invite(args):
    jwt = get_jwt(args.jwt)
    if not jwt:
        print("ERROR: need JWT — pass --jwt TOKEN or set $MODEL_ALPHA_JWT", file=sys.stderr)
        sys.exit(2)
    status, body = request(
        "POST", "/admin/invite",
        body={"max_uses": args.max_uses},
        bearer=jwt,
    )
    print(f"HTTP {status}")
    print_result(status, body)

def cmd_users(args):
    jwt = get_jwt(args.jwt)
    if not jwt:
        print("ERROR: need admin JWT", file=sys.stderr)
        sys.exit(2)
    status, body = request("GET", "/admin/users", bearer=jwt)
    print(f"HTTP {status}")
    if isinstance(body, list):
        users = body
        print(f"{len(users)} users:")
        for u in users:
            if not isinstance(u, dict):
                continue
            u_id = u.get("id", "?")
            u_email = u.get("email", "?")
            u_role = u.get("role", "?")
            u_rpm = u.get("rpm_limit", "?")
            u_daily = u.get("daily_token_limit", "?")
            u_conc = u.get("max_concurrent", "?")
            u_active = u.get("is_active", "?")
            u_keys = u.get("active_keys", "?")
            print(f"  {u_id:25s} {u_email:40s} "
                  f"role={u_role:5s} "
                  f"rpm={u_rpm}/day={u_daily}/"
                  f"conc={u_conc} active={u_active} "
                  f"keys={u_keys}")
    else:
        print_result(status, body)


def cmd_limits(args):
    jwt = get_jwt(args.jwt)
    if not jwt:
        print("ERROR: need admin JWT", file=sys.stderr)
        sys.exit(2)
    payload = {}
    if args.rpm is not None: payload["rpm_limit"] = args.rpm
    if args.daily is not None: payload["daily_token_limit"] = args.daily
    if args.conc is not None: payload["max_concurrent"] = args.conc
    if args.active is not None: payload["is_active"] = int(args.active)
    if not payload:
        print("ERROR: nothing to update — pass --rpm / --daily / --conc / --active", file=sys.stderr)
        sys.exit(2)
    status, body = request(
        "PUT", f"/admin/users/{args.user_id}/limits",
        body=payload, bearer=jwt,
    )
    print(f"HTTP {status}")
    print_result(status, body)


def cmd_quota(args):
    """Verify the API key works + show current /v1/models."""
    key = get_key(args.api_key)
    if not key:
        print("ERROR: need API key (--api-key or $MODEL_ALPHA_KEY or ~/.model-alpha/key)",
              file=sys.stderr)
        sys.exit(2)
    # Use /v1/models (no auth needed) to confirm key format, then a quick
    # call to /v1/chat/completions to verify the key actually authenticates.
    status, body = request("POST", "/v1/chat/completions",
                           body={"messages": [{"role": "user", "content": "ping"}],
                                 "max_tokens": 1},
                           bearer=key, timeout=15)
    print(f"HTTP {status}")
    if status == 200:
        print(f"API key valid: {key[:8]}...{key[-4:]}")
    elif status == 401:
        print("API key rejected (401). Re-register or mint a new key.")
    else:
        print_result(status, body)


def cmd_keys_create(args):
    jwt = get_jwt(args.jwt)
    if not jwt:
        print("ERROR: need JWT — pass --jwt TOKEN or set $MODEL_ALPHA_JWT", file=sys.stderr)
        sys.exit(2)
    status, body = request(
        "POST", "/keys", body={"name": args.name}, bearer=jwt,
    )
    print(f"HTTP {status}")
    if isinstance(body, dict) and "key" in body:
        print(f"key_prefix: {body['key_prefix']}")
        print(f"plaintext:  {body['key']}")
        print(f"\n⚠️  Save this now — it won't be shown again.")
        if args.save_key:
            save_credential(body["key"], KEY_PATH)
            print(f"  export MODEL_ALPHA_KEY=$(cat {KEY_PATH})")
    else:
        print_result(status, body)


def cmd_keys_list(args):
    jwt = get_jwt(args.jwt)
    if not jwt:
        print("ERROR: need JWT", file=sys.stderr)
        sys.exit(2)
    status, body = request("GET", "/keys", bearer=jwt)
    print(f"HTTP {status}")
    if isinstance(body, list):
        keys_list = body
        print(f"{len(keys_list)} key(s):")
        for k in keys_list:
            if not isinstance(k, dict):
                continue
            k_id = k.get("id", "?")
            k_prefix = k.get("key_prefix", "?")
            k_name = k.get("name", "?")
            k_revoked = k.get("revoked", "?")
            k_last = k.get("last_used_at", "never")
            print(f"  {k_id:25s} {k_prefix:15s} "
                  f"name={k_name!s:20s} revoked={k_revoked} "
                  f"last_used={k_last}")
    else:
        print_result(status, body)


def cmd_audit(args):
    """Audit a Solidity contract.

    Three modes:
      --functions (default): use the bundled JS to extract per-function data
        with call graphs, post each in the SFT training format the model was
        fine-tuned on. Highest fidelity, highest latency (N API calls).
      --whole-contract: post the whole file as one prompt (legacy mode,
        useful for quick scans where you don't care about per-function shape).
      --anon: same as --functions but uses the anonymous endpoint
        (no auth, per-IP rate limited). Suitable for casual testing without
        an API key.
    """
    # ── Resolve contract source ──
    if args.stdin:
        contract_src = sys.stdin.read()
        contract_name = args.name or "<stdin>"
    elif args.contract:
        path = Path(args.contract)
        if not path.exists():
            print(f"ERROR: file not found: {path}", file=sys.stderr)
            sys.exit(2)
        contract_src = path.read_text()
        contract_name = args.name or path.name
    else:
        print("ERROR: pass --contract PATH or --stdin", file=sys.stderr)
        sys.exit(2)

    # ── Mode: --functions (default, SFT-aligned) ──
    if args.functions or args.anon:
        return _audit_per_function(
            contract_name=contract_name,
            contract_src=contract_src,
            args=args,
        )

    # ── Mode: --whole-contract (legacy) ──
    return _audit_whole_contract(
        contract_name=contract_name,
        contract_src=contract_src,
        args=args,
    )


def _audit_per_function(contract_name: str, contract_src: str, args) -> None:
    """Extract per-function data via the bundled JS call-graph tool, post each in SFT format.

    This matches the algorithm used to generate training data — each call to
    /v1/chat/completions (or /v1/audit-anon) carries ONE function in the
    shape `## Contract: ... ## Function: ... ### Source Code ... ### Called
    Functions (call graph context) ...`.
    """
    import subprocess
    import tempfile
    from pathlib import Path

    # JS tool needs a file path. Write to a temp .sol so the parser can read it.
    with tempfile.NamedTemporaryFile(mode="w", suffix=".sol", delete=False) as f:
        f.write(contract_src)
        tmp_path = f.name

    # Locate the bundled JS tool: <skill>/solidity-graph/get_function_graph.js
    js_tool = Path(__file__).resolve().parent.parent / "solidity-graph" / "get_function_graph.js"
    if not js_tool.exists():
        print(f"ERROR: JS tool not found at {js_tool}", file=sys.stderr)
        sys.exit(1)

    script = (
        f"const {{ analyzeSolidityContract }} = require({json.dumps(str(js_tool))});\n"
        f"const r = analyzeSolidityContract(process.argv[1]);\n"
        f"process.stdout.write(JSON.stringify(r));"
    )

    try:
        try:
            r = subprocess.run(
                ["node", "-e", script, tmp_path],
                capture_output=True, text=True, timeout=60,
            )
        except FileNotFoundError:
            print("ERROR: node.js is required for the call-graph tool. "
                  "Install from https://nodejs.org", file=sys.stderr)
            sys.exit(1)
        if r.returncode != 0:
            print(f"ERROR: JS tool failed: {r.stderr.strip() or r.stdout.strip()}",
                  file=sys.stderr)
            sys.exit(1)
        analysis = json.loads(r.stdout)
        funcs_raw = analysis.get("functions", {})
        # JS tool returns {functionName: {source, calls, visibility, parameters, modifiers}}
        # Convert to a list of records the CLI uses downstream
        funcs = []
        cname_for_post = args.name or contract_name.split(".")[0]
        for fname, fdata in funcs_raw.items():
            funcs.append({
                "function": fname,
                "source": fdata.get("source", ""),
                "calls": fdata.get("calls", []) or [],
            })
    finally:
        Path(tmp_path).unlink(missing_ok=True)

    if not funcs:
        print("ERROR: no functions extracted from contract", file=sys.stderr)
        sys.exit(2)

    print(f"Extracted {len(funcs)} function(s) from {contract_name}:",
          file=sys.stderr)
    for f in funcs:
        print(f"  - {f['function']} ({len(f['calls'])} callee(s))",
              file=sys.stderr)

    # ── Determine which endpoint + auth to use ──
    endpoint = "/v1/audit-anon" if args.anon else "/v1/chat/completions"
    bearer = None
    if not args.anon:
        bearer = get_key(args.api_key)
        if not bearer:
            print("ERROR: need API key for authenticated mode "
                  "(--api-key or $MODEL_ALPHA_KEY or ~/.model-alpha/key)",
                  file=sys.stderr)
            print("       (use --anon for no-auth mode)",
                  file=sys.stderr)
            sys.exit(2)

    # ── Audit each function ──
    vulnerable_count = 0
    safe_count = 0
    for i, f in enumerate(funcs, 1):
        print(f"\n{'=' * 60}", file=sys.stderr)
        print(f"[{i}/{len(funcs)}] {f['function']}", file=sys.stderr)
        print(f"{'=' * 60}", file=sys.stderr)

        # Build the SFT-shaped input string (matches training data exactly)
        sft_input = build_sft_input(
            contract_name=cname_for_post,
            function_name=f["function"],
            source=f["source"],
            calls=f["calls"],
        )

        if args.anon:
            # /v1/audit-anon takes the structured payload — server rebuilds SFT
            payload = {
                "contract": cname_for_post,
                "function": f["function"],
                "source": f["source"],
                "calls": f["calls"],
            }
        else:
            # Auth mode: build the SFT-shaped user message manually
            user_msg = "Analyze this smart contract function for potential vulnerabilities.\n\n" + sft_input
            payload = {
                "model": "model-alpha",
                "messages": [{"role": "user", "content": user_msg}],
                "max_tokens": args.max_tokens,
                "temperature": args.temperature,
            }

        status, body = request(
            "POST", endpoint, body=payload,
            bearer=bearer, timeout=args.timeout,
        )
        if status == 200 and isinstance(body, dict):
            content = body.get("choices", [{}])[0].get("message", {}).get(
                "content", "<no content>")
            print(f"=== {cname_for_post}.{f['function']} ===")
            print(content)
            if "VULNERABLE" in content.upper():
                vulnerable_count += 1
            elif "SAFE" in content.upper():
                safe_count += 1
            if args.json:
                print(f"\n--- usage: {body.get('usage', {})} ---",
                      file=sys.stderr)
        else:
            print(f"HTTP {status}", file=sys.stderr)
            print_result(status, body)
            if status == 429:
                print(f"\n⛔ Rate limit hit. Skipping remaining functions.",
                      file=sys.stderr)
                break

    print(f"\n{'=' * 60}", file=sys.stderr)
    print(f"SUMMARY: {len(funcs)} function(s) audited, "
          f"{vulnerable_count} VULNERABLE, {safe_count} SAFE",
          file=sys.stderr)
    print(f"{'=' * 60}", file=sys.stderr)


def _format_callees(calls: list) -> str:
    """Render the JS tool's `calls` list as human-readable text for the SFT input."""
    if not calls:
        return "(no callees found)"
    lines = []
    for c in calls:
        if isinstance(c, str):
            lines.append(c)
            continue
        if not isinstance(c, dict):
            continue
        ctype = c.get("type", "call")
        if ctype == "internal":
            name = c.get("target", c.get("method", "?"))
        elif ctype == "library":
            lib = c.get("library", "?")
            method = c.get("method", "?")
            name = f"{lib}.{method}"
        else:
            name = c.get("target") or c.get("method") or "?"
        params = c.get("parameters", [])
        params_str = ", ".join(str(p) for p in params) if params else ""
        lines.append(f"- {ctype}: {name}({params_str})")
    return "\n".join(lines) if lines else "(no callees found)"


def build_sft_input(contract_name: str, function_name: str, source: str, calls: list) -> str:
    """Format a function into the exact SFT input shape (matches training data).

    Format from sft_final.jsonl:

        ## Contract: <name>
        ## Function: <func>()

        ### Source Code
        ```solidity
        <source>
        ```

        ### Called Functions (call graph context)
        <callees or "(no callees found)">
    """
    callees = _format_callees(calls)
    return (
        f"## Contract: {contract_name}\n"
        f"## Function: {function_name}\n"
        f"\n"
        f"### Source Code\n"
        f"```solidity\n"
        f"{source}\n"
        f"```\n"
        f"\n"
        f"### Called Functions (call graph context)\n"
        f"{callees}"
    )


def _audit_whole_contract(contract_name: str, contract_src: str, args) -> None:
    """Legacy: post the whole file as one prompt."""
    key = get_key(args.api_key)
    if not key:
        print("ERROR: need API key (--api-key or $MODEL_ALPHA_KEY or ~/.model-alpha/key)",
              file=sys.stderr)
        sys.exit(2)
    system_prompt = (
        "You are a senior Solidity security auditor. Review the contract "
        "and identify vulnerabilities with severity (Critical/High/Medium/"
        "Low/Info), line numbers, and concrete fix recommendations. "
        "End with: Verdict: VULNERABLE or Verdict: SAFE."
    )
    user_question = args.question or (
        f"Review this Solidity contract for security vulnerabilities.\n"
        f"Contract: {contract_name}\n"
        "Output each finding as:\n"
        "  - [Severity] Line(s): <range> — <one-line summary>\n"
        "  - Fix: <one-line recommendation>\n"
    )
    user_prompt = user_question + f"\n```solidity\n{contract_src}\n```"
    payload = {
        "model": "model-alpha",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "max_tokens": args.max_tokens,
        "temperature": args.temperature,
    }
    print(f"Auditing {contract_name} ({len(contract_src)} bytes, "
          f"{len(contract_src.splitlines())} lines) ...", file=sys.stderr)
    status, body = request(
        "POST", "/v1/chat/completions",
        body=payload, bearer=key, timeout=args.timeout,
    )
    print(f"HTTP {status}", file=sys.stderr)
    if status == 200 and isinstance(body, dict):
        choice = body.get("choices", [{}])[0]
        message = choice.get("message", {})
        content = message.get("content", "<no content>")
        print(content)
        if args.json:
            usage = body.get("usage", {})
            print(f"\n--- usage: {usage} ---", file=sys.stderr)
    else:
        print_result(status, body)


def cmd_audit_anon_limits(args):
    """Show the per-IP limits on the anonymous endpoint."""
    status, body = request("GET", "/v1/audit-anon/limits")
    print(f"HTTP {status}")
    print_result(status, body)


def cmd_audit_functions(args):
    """Same as `audit --functions --anon` — convenience command."""
    args.anon = True
    args.functions = True
    cmd_audit(args)


# ── Argparse ──────────────────────────────────────────────────────────────


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="model_alpha_cli",
        description="CLI for the Model Alpha Solidity vulnerability API",
    )
    p.add_argument("--url", default=None,
                   help=f"Portal base URL (default: $MODEL_ALPHA_URL or {DEFAULT_URL})")

    sub = p.add_subparsers(dest="cmd", required=True)

    # health
    h = sub.add_parser("health", help="GET /health")
    h.set_defaults(func=cmd_health)

    # models
    m = sub.add_parser("models", help="GET /v1/models (OpenAI-compat)")
    m.set_defaults(func=cmd_models)

    # register
    r = sub.add_parser("register", help="POST /register — create a user")
    r.add_argument("--email", required=True)
    r.add_argument("--password", required=True)
    r.add_argument("--invite", required=True, help="INVITE-XXXXXXXXXXXXXXXX")
    r.set_defaults(func=cmd_register)

    # login
    lo = sub.add_parser("login", help="POST /login — get JWT")
    lo.add_argument("--email", required=True)
    lo.add_argument("--password", required=True)
    lo.add_argument("--save-creds", action="store_true",
                    help="Save JWT to ~/.model-alpha/jwt")
    lo.set_defaults(func=cmd_login)

    # admin: invite / users / limits
    ai = sub.add_parser("invite", help="POST /admin/invite (admin)")
    ai.add_argument("--max-uses", type=int, default=5)
    ai.add_argument("--jwt", default=None)
    ai.set_defaults(func=cmd_invite)

    au = sub.add_parser("users", help="GET /admin/users (admin)")
    au.add_argument("--jwt", default=None)
    au.set_defaults(func=cmd_users)

    al = sub.add_parser("limits", help="PUT /admin/users/{id}/limits (admin)")
    al.add_argument("--user-id", required=True)
    al.add_argument("--rpm", type=int, default=None)
    al.add_argument("--daily", type=int, default=None)
    al.add_argument("--conc", type=int, default=None)
    al.add_argument("--active", type=int, default=None,
                    help="1=active, 0=disabled")
    al.add_argument("--jwt", default=None)
    al.set_defaults(func=cmd_limits)

    # quota
    q = sub.add_parser("quota", help="Verify API key works")
    q.add_argument("--api-key", default=None)
    q.set_defaults(func=cmd_quota)

    # keys subcommand
    keys_p = sub.add_parser("keys", help="Manage API keys (JWT)")
    keys_sub = keys_p.add_subparsers(dest="keys_cmd", required=True)

    kc = keys_sub.add_parser("create", help="POST /keys")
    kc.add_argument("--name", default="default")
    kc.add_argument("--save-key", action="store_true",
                    help="Save to ~/.model-alpha/key")
    kc.add_argument("--jwt", default=None)
    kc.set_defaults(func=cmd_keys_create)

    kl = keys_sub.add_parser("list", help="GET /keys")
    kl.add_argument("--jwt", default=None)
    kl.set_defaults(func=cmd_keys_list)

    # audit (SFT-aligned per-function by default, --anon for no-auth)
    a = sub.add_parser("audit", help="Audit a Solidity contract (SFT-aligned per-function by default)")
    src = a.add_mutually_exclusive_group(required=True)
    src.add_argument("--contract", help="Path to .sol file")
    src.add_argument("--stdin", action="store_true", help="Read contract from stdin")
    mode = a.add_mutually_exclusive_group()
    mode.add_argument("--functions", action="store_true", default=True,
                      help="Per-function mode using bundled JS call-graph extractor (default)")
    mode.add_argument("--whole-contract", dest="functions", action="store_false",
                      help="Whole-contract legacy mode")
    mode.add_argument("--anon", action="store_true",
                      help="Use anonymous /v1/audit-anon (no auth, per-IP rate limit)")
    a.add_argument("--name", default=None, help="Contract name (default: filename)")
    a.add_argument("--question", "-q", default=None,
                   help="Custom user prompt (whole-contract mode only)")
    a.add_argument("--max-tokens", type=int, default=1024)
    a.add_argument("--temperature", type=float, default=0.1)
    a.add_argument("--api-key", default=None,
                   help="API key (auto from env if --anon is NOT used)")
    a.add_argument("--timeout", type=int, default=180)
    a.add_argument("--json", action="store_true", help="Also print JSON metadata")
    a.set_defaults(func=cmd_audit)

    # audit-functions (alias for audit --functions --anon)
    af = sub.add_parser("audit-functions",
                        help="Convenience: audit per-function, anonymous, no auth")
    af_src = af.add_mutually_exclusive_group(required=True)
    af_src.add_argument("--contract", help="Path to .sol file")
    af_src.add_argument("--stdin", action="store_true", help="Read contract from stdin")
    af.add_argument("--name", default=None, help="Contract name (default: filename)")
    af.add_argument("--max-tokens", type=int, default=1024)
    af.add_argument("--temperature", type=float, default=0.1)
    af.add_argument("--timeout", type=int, default=180)
    af.add_argument("--json", action="store_true", help="Also print JSON metadata")
    af.set_defaults(func=cmd_audit_functions)

    # audit-limits (show anon limits)
    al2 = sub.add_parser("audit-limits",
                         help="Show per-IP limits on the anonymous audit endpoint")
    al2.set_defaults(func=cmd_audit_anon_limits)

    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.url:
        os.environ["MODEL_ALPHA_URL"] = args.url
    args.func(args)


if __name__ == "__main__":
    main()
