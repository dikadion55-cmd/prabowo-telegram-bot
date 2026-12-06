# Prabowo Telegram Bot

Bot Telegram yang **langsung ngerjain** apa yang lo ketik. Real-time, nggak ada antrean.

---

## Arsitektur

```
┌─────────────┐   pesan    ┌──────────────┐   stream   ┌──────────────┐
│  Telegram   │ ─────────► │  Railway     │ ─────────► │  xingchiapi  │
│  (lo)       │ ◄───────── │  main.py     │ ◄───────── │  /responses  │
└─────────────┘   jawaban  └──────────────┘    SSE     └──────────────┘
```

Satu proses, satu file. Bot polling Telegram terus-terusan di Railway, tiap pesan masuk langsung dikerjain lewat LLM dan dibales di tempat.

**Nggak butuh:** database, volume, domain publik, worker, queue API.
**Butuh:** 1 service Railway + 3 env var wajib.

---

## Yang bisa dilakukan bot

| Fitur | Cara pakai |
|---|---|
| **Chat biasa** | Ketik apa aja → dijawab `gpt-6.1-sol` + web search |
| **Real-time** | Pesan progress di-update tiap ~1,5 detik, lalu jadi jawaban final |
| **Kirim gambar** | Kirim foto, caption opsional |
| **Kirim dokumen** | PDF, txt, md, csv, json, kode — maks 20 MB |
| **Ingat konteks** | 20 pesan terakhir per chat |
| **Tes LLM** | `/ping` |

---

## Perintah

| Perintah | Fungsi |
|---|---|
| `/start` | Sapa + reset riwayat |
| `/help` | Cara pakai singkat |
| `/reset` | Hapus riwayat percakapan |
| `/status` | Model, endpoint, status key, web search |
| `/ping` | Tes koneksi LLM + ukur latency |

---

## Environment variables

| Variable | Wajib | Default | Keterangan |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | — | Dari BotFather |
| `LLM_API_KEY` | ✅ | — | Key xingchiapi |
| `ALLOWED_CHAT_IDS` | ✅ | — | Chat ID yang boleh pakai, pisah koma |
| `LLM_BASE_URL` | | `https://api.xingchiapi.com/v1` | |
| `LLM_MODEL` | | `gpt-6.1-sol` | |
| `LLM_USER_AGENT` | | `codex_cli_rs/0.50.0` | **Jangan diubah** — kunci whitelist |
| `WEB_SEARCH` | | `1` | `0` buat matiin web search |
| `SYSTEM_PROMPT` | | (ada default) | Ganti persona bot |

---

## Deploy ke Railway

### 1. Environment variables

Tab **Variables** → **Raw Editor**:

```
TELEGRAM_BOT_TOKEN=<token dari BotFather>
ALLOWED_CHAT_IDS=<chat id lo>
LLM_API_KEY=<key xingchiapi>
LLM_BASE_URL=https://api.xingchiapi.com/v1
LLM_MODEL=gpt-6.1-sol
LLM_USER_AGENT=codex_cli_rs/0.50.0
WEB_SEARCH=1
```

### 2. Build & start

Railway baca `Dockerfile` otomatis. Start command: `python main.py`.

Nggak perlu volume, nggak perlu domain, nggak perlu `PORT`.

### 3. Cek jalan

Log harus muncul dua baris ini:

```
prabowo-bot - INFO - start bot | model=gpt-6.1-sol | endpoint=https://api.xingchiapi.com/v1/responses | web_search=True
telegram.ext.Application - INFO - Application started
```

Lalu kirim `/ping` ke bot di Telegram. Harus balas `LLM hidup (x.xs). Balasan: ok`.

---

## Jalanin lokal

```bash
cp .env.example .env      # isi 3 var wajib
export $(grep -v '^#' .env | xargs)
pip install -r requirements.txt
python main.py
```

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `Conflict: terminated by other getUpdates` | Ada 2 instance bot jalan (Railway + lokal) | Matiin salah satu. Telegram cuma izinin 1 polling per token |
| `client_not_allowed` | `LLM_USER_AGENT` diubah | Kembalikan ke `codex_cli_rs/0.50.0` |
| `chat_completions_disabled` | Pakai endpoint lama | Harus `/v1/responses` |
| `HTTP 401 API_KEY_REQUIRED` | `LLM_API_KEY` kosong/salah | Isi di Railway Variables |
| Balas `Akses ditolak` | Chat ID nggak ada di `ALLOWED_CHAT_IDS` | Bot kasih tau ID lo di pesan itu — tambahin |
| Jawaban kepotong jadi beberapa pesan | Lebih dari 4.000 char | Normal, Telegram batasi per pesan |
| Bot diem aja | Deploy crash | Deployments → View Logs |
| Jawaban lama (30–60 detik) | Web search nge-fetch banyak sumber | Normal. Matiin `WEB_SEARCH=0` kalau mau cepat |

---

## Batasan yang perlu lo tau

| Batasan | Sebab |
|---|---|
| Nggak bisa voice note | xingchiapi nggak punya endpoint audio (404 semua) |
| Cuma 1 model | Provider cuma punya `gpt-6.1-sol`, nggak ada fallback |
| File maks 20 MB | Batas Bot API Telegram |
| Isi dokumen dipotong 60.000 char | Biar konteks nggak jebol |
| Riwayat ilang kalau redeploy | Disimpan di memori, bukan database |
| Cuma 1 instance | Token Telegram nggak boleh dipolling dua proses |

---

## Catatan jujur soal xingchiapi

Namanya "公益站" (situs amal). Model bisnis begini biasanya relay atau akun patungan. Risikonya: bisa mati tiba-tiba, key kebaca admin, rate limit ketat.

Buat kerja pribadi oke. Jangan taruh data sensitif, jangan simpan duit banyak di sana.
