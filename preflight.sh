#!/usr/bin/env bash
# Cek cepat sebelum deploy: dependency, sintaks, env var wajib.
# Pakai: bash preflight.sh
set -u
cd "$(dirname "$0")"

ok() { printf "  \033[32m✓\033[0m %s\n" "$1"; }
bad() { printf "  \033[31m✗\033[0m %s\n" "$1"; FAIL=1; }
FAIL=0

echo "== file wajib =="
for f in main.py Dockerfile requirements.txt railway.toml; do
  [ -f "$f" ] && ok "$f" || bad "$f hilang"
done

echo "== sintaks python =="
python3 -m py_compile main.py && ok "main.py compiles" || bad "main.py error sintaks"

echo "== env var =="
if [ -n "${TELEGRAM_BOT_TOKEN:-}" ]; then ok "TELEGRAM_BOT_TOKEN ada"; else bad "TELEGRAM_BOT_TOKEN kosong"; fi
if [ -n "${LLM_API_KEY:-}" ]; then ok "LLM_API_KEY ada"; else bad "LLM_API_KEY kosong"; fi
if [ -n "${ALLOWED_CHAT_IDS:-}" ]; then ok "ALLOWED_CHAT_IDS=$ALLOWED_CHAT_IDS"; else echo "  ! ALLOWED_CHAT_IDS kosong (semua orang boleh pakai)"; fi

echo "== tes LLM (butuh LLM_API_KEY) =="
if [ -n "${LLM_API_KEY:-}" ]; then
  BASE="${LLM_BASE_URL:-https://api.subq.ai/v1}"
  MODEL="${LLM_MODEL:-subq-savant-1.4}"
  CODE=$(curl -s -m 60 -o /tmp/llm_out.json -w '%{http_code}' \
    -X POST "$BASE/responses" \
    -H "Authorization: Bearer $LLM_API_KEY" \
    -H "Content-Type: application/json" \
    -d "{\"model\":\"$MODEL\",\"input\":[{\"role\":\"user\",\"content\":\"Balas satu kata: ok\"}],\"stream\":false,\"store\":false}")
  if [ "$CODE" = "200" ]; then ok "LLM balas 200"; else bad "LLM HTTP $CODE: $(head -c 200 /tmp/llm_out.json)"; fi
else
  echo "  - dilewati"
fi

echo
[ "$FAIL" = "0" ] && echo "SIAP DEPLOY" || echo "ADA YANG BELUM BERES"
exit "$FAIL"
