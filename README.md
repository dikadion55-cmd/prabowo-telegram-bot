# Prabowo Telegram Bot

Bot Telegram yang **langsung ngerjain** apa yang lo ketik. Real-time, nggak ada antrean.

---

## Arsitektur

```
┌─────────────┐   pesan    ┌──────────────┐   stream   ┌──────────────┐
│  Telegram   │ ─────────► │  Railway     │ ─────────► │  SubQ        │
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
| **Chat biasa** | Ketik apa aja → dijawab `subq-savant-1.4` + web search |
| **Real-time** | Status 🧠 mikir / 🌐 cari di web, lalu teks ngalir tiap ~1,5 detik |
| **Kirim gambar** | Kirim foto, caption opsional |
| **Kirim dokumen** | PDF, txt, md, csv, json, kode — diupload, masuk konteks 4M |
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
| `LLM_API_KEY` | ✅ | — | Key SubQ (console.subq.ai) |
| `ALLOWED_CHAT_IDS` | ✅ | — | Chat ID yang boleh pakai, pisah koma |
| `LLM_BASE_URL` | | `https://api.subq.ai/v1` | |
| `LLM_MODEL` | | `subq-savant-1.4` | atau `subq-savant-latest` |
| `REASONING_EFFORT` | | `high` | `low` / `high` / `max` |
| `WEB_SEARCH` | | `1` | `0` buat matiin web search |
| `LLM_USER_AGENT` | | (kosong) | Cuma perlu buat provider whitelist (xingchiapi) |
| `SYSTEM_PROMPT` | | (ada default) | Ganti persona bot |

---

## Deploy ke Railway

### 1. Environment variables

Tab **Variables** → **Raw Editor**:

```
TELEGRAM_BOT_TOKEN=<token dari BotFather>
ALLOWED_CHAT_IDS=<chat id lo>
LLM_API_KEY=<key SubQ, dari console.subq.ai>
LLM_BASE_URL=https://api.subq.ai/v1
LLM_MODEL=subq-savant-1.4
REASONING_EFFORT=high
WEB_SEARCH=1
```

### 2. Build & start

Railway baca `Dockerfile` otomatis. Start command: `python main.py`.

Nggak perlu volume, nggak perlu domain, nggak perlu `PORT`.

### 3. Cek jalan

Log harus muncul dua baris ini:

```
prabowo-bot - INFO - start bot | model=subq-savant-1.4 | endpoint=https://api.subq.ai/v1/responses | web_search=True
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
| `401 invalid_api_key` | Key SubQ salah/kosong | Ambil ulang di [console.subq.ai](https://console.subq.ai/api-keys) |
| `429 rate_limit_exceeded` | Lewat 250 req/menit atau 5,5M token/menit | Tunggu 1 menit, retry |
| `429 model_rejected_request` | Model lagi sibuk | Retry dengan backoff |
| `400 unsupported_value` | Kirim `reasoning.effort: none` | Savant wajib reasoning: `low`/`high`/`max` |
| `409 file_not_ready` | File belum selesai diproses | Bot nunggu otomatis sampai `processed` |
| `client_not_allowed` | Pakai xingchiapi tanpa UA | Set `LLM_USER_AGENT=codex_cli_rs/0.50.0` |
| Balas `Akses ditolak` | Chat ID nggak ada di `ALLOWED_CHAT_IDS` | Bot kasih tau ID lo di pesan itu — tambahin |
| Jawaban kepotong jadi beberapa pesan | Lebih dari 4.000 char | Normal, Telegram batasi per pesan |
| Bot diem aja | Deploy crash | Deployments → View Logs |
| Jawaban lama (30–60 detik) | Web search nge-fetch banyak sumber | Normal. Matiin `WEB_SEARCH=0` kalau mau cepat |

---

## Batasan yang perlu lo tau

| Batasan | Sebab |
|---|---|
| Nggak bisa voice note | SubQ nggak punya endpoint audio/transkripsi |
| Savant masih **preview** | Bisa berubah sewaktu-waktu |
| Gambar maks 10 MB | Batas upload SubQ untuk image |
| File maks 20 MB | Batas Bot API Telegram |
| Jawaban 20–60 detik | Savant selalu reasoning dulu sebelum jawab |
| Isi dokumen dipotong 60.000 char | Biar konteks nggak jebol |
| Riwayat ilang kalau redeploy | Disimpan di memori, bukan database |
| Cuma 1 instance | Token Telegram nggak boleh dipolling dua proses |

---

## Soal SubQ

SubQ (Subquadratic) bikin model dengan arsitektur **SSA (Subquadratic Sparse Attention)** — bukan transformer biasa. Klaimnya: konteks 4 juta token dengan biaya jauh lebih murah.

| Item | Nilai |
|---|---|
| Model | `subq-savant-1.4` (preview), 4M konteks |
| Input | Teks + gambar (gambar harus diupload dulu) |
| Reasoning | Selalu aktif — `low` / `high` / `max` |
| Rate limit | 250 req/menit, 5,5M token/menit |
| Retensi | Prompt & output dihapus dalam 60 hari |
| Harga | Cek [docs](https://docs.subq.ai/using-the-api/models/) — di halaman resmi tertulis gratis saat preview |

Catatan jujur: Savant masih **preview**, dan ini perusahaan riset kecil — belum se-stabil OpenAI/Anthropic. Buat kerja pribadi oke, tapi jangan jadi satu-satunya jalan buat hal kritis.

**Ganti provider** cuma butuh 2 env var: `LLM_BASE_URL` + `LLM_MODEL`. Kodenya OpenAI-compatible, jadi OpenAI, DeepSeek, atau xingchiapi juga jalan.
