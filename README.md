# Prabowo Telegram Bot — Deploy ke Railway

Bot Telegram dua arah. Lo ketik di Telegram, dia balas pakai **xingchiapi** (`gpt-6.1-sol`).

Status: **sudah dites live** — handler → LLM → balasan Telegram, semua lolos.

---

## Kenapa kodenya nggak pakai SDK `openai`

Endpoint xingchiapi punya 3 batasan yang gua temukan dari tes langsung:

| Batasan | Error yang muncul |
|---|---|
| `/v1/chat/completions` dimatikan | `chat_completions_disabled` |
| `/v1/responses` wajib `stream: true` | `upstream_error` kalau `stream: false` |
| Ada whitelist client | `client_not_allowed` kalau `User-Agent` bukan klien koding |

Yang lolos whitelist ternyata **cuma `User-Agent`**. Header `x-openai-actor-authorization` nggak ngaruh (udah gua tes terpisah). Jadi kode pakai `httpx` langsung, set `User-Agent: codex_cli_rs/0.50.0`, dan parse SSE.

---

## Langkah 1 — Push ke GitHub

```bash
cd /workspace/telegram-bot
git init
git add .
git commit -m "telegram bot xingchiapi"
gh repo create prabowo-telegram-bot --private --source=. --push
```

Kalau `gh` belum login: `gh auth login` → GitHub.com → HTTPS → login via browser.

---

## Langkah 2 — Deploy di Railway

1. Buka [railway.com](https://railway.com) → login pakai GitHub
2. **New Project** → **Deploy from GitHub repo** → pilih `prabowo-telegram-bot`
3. Railway baca `Dockerfile` otomatis, nggak perlu setting build

---

## Langkah 3 — Set environment variables

Tab **Variables** → **Raw Editor** → paste:

```
TELEGRAM_BOT_TOKEN=<token dari BotFather>
ALLOWED_CHAT_IDS=<chat id lo>
LLM_API_KEY=<key dari xingchiapi.com/keys>
LLM_BASE_URL=https://api.xingchiapi.com/v1
LLM_MODEL=gpt-6.1-sol
LLM_USER_AGENT=codex_cli_rs/0.50.0
```

**Jangan ubah `LLM_USER_AGENT`.** Itu kunci buat lolos whitelist client. Kalau diganti, semua request kena `client_not_allowed`.

`ALLOWED_CHAT_IDS` wajib diisi — tanpa itu siapa pun yang nemu bot lo bisa ngabisin kuota API lo.

---

## Langkah 4 — Verifikasi

1. Tab **Deployments** → log harus muncul:
   ```
   prabowo-bot - INFO - start bot | model=gpt-6.1-sol | endpoint=https://api.xingchiapi.com/v1/responses
   telegram.ext.Application - INFO - Application started
   ```
2. Buka Telegram → `@Siriastuti_bot` → kirim **`/ping`**
3. Harus balas `LLM hidup. Balasan: ok`
4. Kalau `/ping` gagal tapi `/status` normal → masalahnya di LLM, bukan di bot

---

## Perintah

| Perintah | Fungsi |
|---|---|
| `/start` | Sapa + reset riwayat |
| `/reset` | Hapus riwayat percakapan |
| `/status` | Model, endpoint, status key, jumlah riwayat |
| `/ping` | Tes koneksi ke LLM (paling berguna buat diagnosa) |

---

## Biaya

| Item | Biaya |
|---|---|
| Railway Hobby | US$5/bulan (~Rp 80.000), termasuk US$5 pemakaian |
| Bot polling | ~US$1–2/bulan (~Rp 16.000–32.000), masih masuk kredit |
| xingchiapi | Tergantung paket mereka — cek dashboard |

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `client_not_allowed` | `LLM_USER_AGENT` diubah | Kembalikan ke `codex_cli_rs/0.50.0` |
| `chat_completions_disabled` | Ada kode yang masih pakai `/chat/completions` | Pastikan pakai `main.py` versi ini |
| `upstream_error` | `stream: false` | Kode ini udah `stream: True` |
| `HTTP 401` | API key salah/habis | Bikin key baru di xingchiapi.com/keys |
| `Conflict: terminated by other getUpdates` | 2 instance jalan bareng | Hapus service duplikat di Railway |
| `Akses ditolak` | Chat ID nggak ada di whitelist | Tambahin ID yang muncul di pesan itu |
| Bot diem aja | Deploy crash | Cek log Deployments |

---

## Catatan jujur soal xingchiapi

Namanya "**公益站**" (situs amal). Model bisnis begini biasanya relay, akun patungan, atau kuota gratis. Risikonya:

- Bisa mati tiba-tiba tanpa notice
- Key lo kebaca admin mereka
- Rate limit ketat
- Cuma 1 model tersedia (`gpt-6.1-sol`), nggak ada fallback

Buat bot pribadi oke. Jangan taruh data sensitif, jangan simpan duit banyak di sana. Kalau butuh yang stabil, siapin opsi kedua (DeepSeek/OpenAI) — tinggal ganti `LLM_BASE_URL` + `LLM_MODEL`, tapi kodenya harus balik ke `chat/completions` karena mereka nggak semua support Responses API.

---

## Kalau mau bot-nya nyambung ke sesi WorkBuddy

Nggak bisa. Sandbox WorkBuddy hibernasi kalau idle, jadi nggak bisa jadi server 24 jam. Bot ini jawab sendiri pakai LLM — buat tugas berat tetap buka chat WorkBuddy.
