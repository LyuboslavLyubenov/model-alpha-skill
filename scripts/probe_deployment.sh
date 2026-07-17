#!/usr/bin/env bash
# probe_deployment.sh — Re-runnable health probe for the Model Alpha Modal stack.
#
# Hits every documented Model Alpha URL, prints a status table, and exits non-zero
# if any expected-live endpoint is down. Use this whenever the user asks
# "is model alpha working?" or before/after a redeploy.
#
# Usage:
#   bash scripts/probe_deployment.sh
#   bash scripts/probe_deployment.sh --strict   # exit 1 if any expected-live URL is not 200

set -u

STRICT=0
if [ "${1:-}" = "--strict" ]; then STRICT=1; fi

# Current live URLs (verified 2026-07-14)
URLS=(
  "portal health|https://lyuboss--model-alpha-portal-serve.modal.run/health|LIVE"
  "portal root|https://lyuboss--model-alpha-portal-serve.modal.run/|LIVE"
  "portal v1/models|https://lyuboss--model-alpha-portal-serve.modal.run/v1/models|LIVE"
  "legacy auth|https://lyuboss--model-alpha-api-model-alpha-auth.modal.run/health|LEGACY"
  "inference cold|https://lyuboss--model-alpha-api-model-alpha-inference.modal.run/v1/models|EXPECTED_COLD"
  "x402 stopped|https://lyuboss--model-alpha-x402.modal.run/health|DEAD"
  "old inference dead|https://lyuboss--model-alpha-inference.modal.run/health|DEAD"
  "old portal dead|https://lyuboss--model-alpha-portal.modal.run/health|DEAD"
)

printf "%-22s %-7s %-7s %-9s %s\n" "LABEL" "STATUS" "BYTES" "TIME" "EXPECTED"
printf -- "----------------------------------------------------------------------\n"

ANY_FAIL=0
for entry in "${URLS[@]}"; do
  IFS='|' read -r label url expected <<< "$entry"
  out=$(curl -s -o /tmp/probe_resp.txt -w "%{http_code} %{size_download} %{time_total}" --max-time 10 "$url" 2>&1)
  rc=$?
  http=$(echo "$out" | awk '{print $1}')
  bytes=$(echo "$out" | awk '{print $2}')
  time=$(echo "$out" | awk '{print $3}')
  body=$(head -c 80 /tmp/probe_resp.txt | tr '\n' ' ')
  printf "%-22s %-7s %-7s %-9s %s  %s\n" "$label" "$http" "$bytes" "${time}s" "$expected" "$body"

  case "$expected" in
    LIVE)
      if [ "$http" != "200" ]; then ANY_FAIL=1; fi
      ;;
    LEGACY)
      # Legacy is allowed to be 200 or 404; just informational
      ;;
    EXPECTED_COLD)
      # May be 200 (cold started by this probe) or 404 (still cold)
      ;;
    DEAD)
      # Expect 404 or similar; should NOT return 200
      if [ "$http" = "200" ]; then
        echo "  WARNING: dead URL is now responding 200 — was it revived?"
      fi
      ;;
  esac
done

if [ "$STRICT" = "1" ] && [ "$ANY_FAIL" = "1" ]; then
  echo
  echo "FAIL: at least one LIVE URL is not responding 200."
  exit 1
fi

echo
echo "OK: probe complete."
