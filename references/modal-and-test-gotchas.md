# Modal + Test Gotchas (verified 2026-07-16)

Hard-won lessons from a single session of deploying + testing the Model Alpha portal. Each section ends with the recommended fix.

## 1. `add_local_dir` doesn't auto-rebuild image on file changes

**Symptom:** You added `app/routes/anon.py`, ran `modal deploy deploy_modal.py`, and the new endpoint returns 404.

**Why:** Modal mounts the directory into the image, but image caching kicks in. If only the *contents* of a directory changed (no new top-level files referenced by the deploy script), the cached image is reused and the mount is overlaid at container start — which means new files should be present. So in theory 404 should not happen. In practice, if a `__pycache__` is stale or a `node_modules` is rebuilt, the overlay can mask the new files.

**Fix:**
```bash
modal deploy --no-cache deploy_modal.py
```

If still 404, add a trivial edit to `deploy_modal.py` (e.g. add a comment) to force the full pipeline to re-run.

**Verify endpoint is registered after deploy:**
```python
# Run locally, with portal env vars set
python -c "
import os
os.environ['JWT_SECRET']='x'*64
os.environ['ADMIN_PASSWORD']='TestP@ss123!'
os.environ['ADMIN_EMAIL']='a@a.com'
os.environ['VLLM_ENDPOINT']='http://localhost:1'
from app.main import app
spec = app.openapi()
for path, methods in sorted(spec['paths'].items()):
    for method, _ in methods.items():
        print(f'{method.upper():6s} {path}')
"
```

Compare this output against the live URL via `curl https://lyuboss--model-alpha-portal-serve.modal.run/openapi.json`.

## 2. `monkeypatch.setenv` does not reach already-imported module constants

**Symptom:** Test A sets `LOG_FILE=/tmp/A.jsonl` via monkeypatch. Test B sets it to `/tmp/B.jsonl`. Test B reads its log and sees Test A's lines instead.

**Why:** `app.config.LOG_FILE = os.getenv("LOG_FILE", "usage.jsonl")` is captured **once** at module import. `monkeypatch.setenv` mutates `os.environ` but not the cached module constant. Likewise `app.logger.open(LOG_FILE)` doesn't pick up the new env var.

**Fix (preferred — per-test isolation in autouse fixture):**

```python
# tests/conftest.py
@pytest.fixture(autouse=True)
def _clean_before_each_test(request):
    # ... existing DB cleanup ...

    # Wipe the shared LOG_FILE so each test starts with a fresh log.
    # (monkeypatch.setenv can't reach already-imported LOG_FILE;
    # this works around that without reloading modules.)
    shared_log = os.environ.get("LOG_FILE", "/tmp/portal-test-usage.jsonl")
    if os.path.exists(shared_log):
        try: os.unlink(shared_log)
        except OSError: pass

    yield
```

**Alternative fix (logger reads env at call time):**

```python
# app/logger.py
def _write_log(line: str):
    try:
        import os
        log_path = os.environ.get("LOG_FILE", "/tmp/portal-test-usage.jsonl")
        with open(log_path, "a") as f:
            f.write(line)
    except Exception as e:
        print(f"[logger] write failed: {e!r}", flush=True)
```

Prefer the autouse-fixture fix in tests; the call-time-read fix in production code only if you actually want env-var-swap at runtime (you usually don't).

## 3. `TestClient` `request.client.host` is `"testclient"` — collides on per-IP tests

**Symptom:** Anonymous-IP rate-limit tests pass in isolation but fail in suite order. The 4th call hits the IP bucket.

**Why:** `TestClient` defaults `request.client.host = "testclient"`. Every other test in the file uses the same IP. They all share the bucket.

**Fix:** Send a distinct `X-Forwarded-For` per test:

```python
test_ip = "198.51.100.42"  # RFC 5737 documentation range — never real
r = client.post("/v1/audit-anon", json=payload,
                headers={"X-Forwarded-For": test_ip})
```

Plus reset the limiter backend in each test:

```python
from app.limiter import limiter
limiter._backend = type(limiter._backend)()
```

## 4. Pyright false-positive on `for x in body` after `isinstance(body, list)`

**Symptom:** Pyright reports `Cannot access attribute "get" for class "int"` inside a loop after `isinstance(body, list)` narrowing.

**Why:** Pyright doesn't propagate `list[X]` element narrowing into the loop body when the binding comes from a function-call return value (vs. an annotation).

**Fix (two options):**

```python
# Option A: bind to local var (forces re-narrowing)
if isinstance(body, list):
    items = body
    for item in items:
        if not isinstance(item, dict):
            continue
        v = item.get("key")  # Pyright now knows items[0] is dict|Unknown

# Option B: explicit isinstance check inside the loop
for item in body:
    if not isinstance(item, dict):
        continue
    ...
```

Both work. Option A is more idiomatic; Option B is shorter.

## 5. `test_iter4_logging.py::test_log_request_writes_jsonl` reads the *first* line

**Symptom:** Passing in isolation but failing in suite order.

**Why:** Test reads `f.readline()` and asserts it's `/v1/chat/completions`. If a prior test wrote `/v1/audit-anon` first, this test fails on content (not path).

**Fix:** Truncate LOG_FILE in the autouse fixture (see #2). Also good practice: have this test unlink its log before exercising, so the read is hermetic:

```python
@pytest.mark.asyncio
async def test_log_request_writes_jsonl():
    log_p = Path(LOG_FILE)
    if log_p.exists():
        log_p.unlink()
    await init_db()
    await log_request("u1", "k1", "/v1/chat/completions", {}, None, 0, 0, 5, 200)
    # ... rest of test ...
```

## 6. Modal URL reverse-engineering when an app is cold

**Symptom:** You need the deployment URL pattern to verify a route, but the app is at 0 tasks (cold).

**Pattern:** The pattern is `<workspace>--<app-name>-<asgi-label>.modal.run`. For Modal apps in workspace `lyuboss`:

```
https://lyuboss--<app>.modal.run                # default asgi label
https://lyuboss--<app>-<label>.modal.run        # additional labels
```

Examples actually deployed in this project:

| Description | URL |
|---|---|
| `model-alpha-portal` (`serve`) | `https://lyuboss--model-alpha-portal-serve.modal.run` |
| `model-alpha-vllm` (`serve`) | `https://lyuboss--model-alpha-vllm-serve.modal.run` |
| `model-alpha-api` (`auth`) | `https://lyuboss--model-alpha-api-model-alpha-auth.modal.run` |
| `model-alpha-api` (`inference`) | `https://lyuboss--model-alpha-api-model-alpha-inference.modal.run` |

If the URL returns `404 modal-http: invalid function call` when cold, hit it once with a normal request — Modal will spin up the container on demand.

## 7. `modal app logs` has no `--since` flag in older CLI versions

**Symptom:** `modal app logs --since 5m` fails with `No such option: --since`.

**Fix:** Use `--follow=False` and pipe through `tail`/`head`:

```bash
modal app logs <app-id> 2>&1 | tail -50
```

Or open the dashboard URL:

```bash
echo "https://modal.com/apps/lyuboss/main/deployed/<app-name>"
```

## 8. `.add_local_dir` does NOT pin to git state — files are mounted from your live FS

**Symptom:** Deployed behavior diverges from `git status` because the deploy script mounts files as they exist at deploy time.

**Mitigation:** Always `git add -A` (or equivalent) before `modal deploy`, so what ships reflects what you'd want to ship. The Modal app isn't tied to a git commit; it's tied to whatever was on disk at the moment of deploy.

## 9. IP hashing for the anonymous endpoint

The portal's `/v1/audit-anon` rate-limits by `_anon_id(ip) = "anon:" + sha256(ip)[:16]`. This is stored in the limiter AND in `usage_logs.user_id`. If you ever need to debug "why was this user rate-limited?", grep `usage.jsonl` for the prefix `anon:` and the 16-hex hash.

Verify the IP is not logged plaintext:

```bash
grep -E "([0-9]{1,3}\.){3}[0-9]{1,3}" usage.jsonl | head -5
# should be empty
```

## 10. `INTERNAL_TOKEN` is the only thing standing between an exposed vLLM URL and full abuse

The vLLM endpoint rejects anything without `X-Internal-Token: <value>`. If `INTERNAL_TOKEN` ever leaks (logs, error messages, source code), the vLLM is one URL away from being pwnable. Treat it as a secret:

- Never echo it in `print()` statements
- Never include it in `usage_logs` entries
- Rotate via `modal secret create --force model-alpha-portal-secrets ...` if compromised
