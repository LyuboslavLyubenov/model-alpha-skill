# Security posture

This document summarizes the security posture of the public-facing Model Alpha API.
It is intentionally non-detailed to avoid leaking infrastructure internals. For
operational details (deployment IDs, GPU model, etc.) see the internal deployment
log.

## What runs in public

The portal exposes these endpoints to the public internet:

- `GET /` — landing page
- `GET /health` — liveness check
- `GET /v1/models` — OpenAI-compat model list (no auth)
- `POST /register` — account creation (requires invite code)
- `POST /login` — JWT issuance (rate-limited per IP)
- `GET/POST/DELETE /keys` — API key management (JWT-protected)
- `POST /v1/chat/completions` — authenticated audit (API key)
- `POST /v1/audit-anon` — anonymous audit (per-IP rate-limited)
- `GET /v1/audit-anon/limits` — show anon limits
- `GET /usage`, `GET /usage/logs` — JWT-protected user stats
- `POST /admin/invite`, `GET /admin/users`, `PUT /admin/users/{id}/limits`,
  `GET /admin/logs` — admin-only

## Hardening guarantees

- **HTTPS only.** HSTS, X-Content-Type-Options, X-Frame-Options,
  Referrer-Policy, and CSP are set on every response.
- **Body cap.** Requests over 100 KB are rejected at the middleware layer
  before any handler runs.
- **Per-IP rate limits.** Anonymous endpoints rate-limit by hashed client IP.
  Authenticated endpoints rate-limit by user ID.
- **Per-user rate limits.** Authenticated users get 6 RPM / 30k tokens/day /
  1 concurrent (defaults, configurable by admin per-user).
- **Invite-gated registration.** Registration requires an invite code. Codes
  are 96 bits and rate-limited (3 per IP per hour).
- **Bcrypt-hashed API keys.** API keys are stored as bcrypt hashes; the
  plaintext is shown to the user exactly once on creation.
- **JWT expiry.** JWTs expire after 6 hours.
- **Anonymous IP hashing.** Client IPs are SHA-256 hashed before being used
  as rate-limit buckets or written to logs.
- **Log scrubbing.** API keys, JWTs, and raw prompt/response bodies are
  scrubbed before writing to the audit log.
- **Authenticated proxy.** The inference backend only accepts requests with
  the `X-Internal-Token` header. Direct inference-URL access is rejected.
- **Token isolation.** Users cannot see or use each other's API keys.

## Threat model

The portal defends against:

- **Anonymous abuse.** Per-IP rate limits prevent a single attacker from
  burning GPU time.
- **Brute-force invite codes.** Invite codes are 96 bits and rate-limited.
- **Brute-force passwords.** Passwords are bcrypt-hashed (12 rounds); login
  is rate-limited per IP.
- **Body-size DoS.** 100 KB cap at the middleware.
- **Cross-tenant data leakage.** All queries scope by user ID.
- **Inference URL leakage.** The inference backend validates a shared secret
  header that end users never see.
- **Secret leakage via logs.** Scrubbing is verified by an automated test.

The portal does **not** defend against:

- **Operator compromise.** Whoever has admin JWT / Modal workspace access
  can do anything.
- **Side-channel on the inference backend.** All standard GPU side-channel
  caveats apply.
- **Prompt injection.** End users supply their own contracts and free-form
  prompts; the model may be tricked. Audit outputs should be reviewed by a
  human, not blindly trusted.

## Reporting

If you find a security issue, please open a private issue on the GitHub
repo or email the maintainer listed in the repo metadata. Do not file
public security bugs until they've been acknowledged and fixed.
