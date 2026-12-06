# Prabowo Telegram Bot

Bot Telegram yang bisa **ngerjain tugas lo** — tanpa buka WorkBuddy.

---

## Arsitektur

```
┌─────────────┐   /task     ┌──────────────┐   claim    ┌──────────────┐
│  Telegram   │ ──────────► │  Railway     │ ◄───────── │  WorkBuddy   │
│  (lo)       │ ◄────────── │  bot + queue │            │  (worker)    │
└─────────────┘   hasil     └──────────────┘            └──────────────┘
                                   │
                              SQLite /data
```

**Kenapa queue, bukan langsung?** Sandbox WorkBuddy hibernasi kalau idle. Jadi bot nggak bisa nunggu perintah 24 jam. Solusinya: bot tulis tugas ke antrean, worker (yang jalan di sesi WorkBuddy) ambil dan kerjain, hasilnya dikirim balik ke Telegram.

Konsekuensi: **tugas nggak dikerjain real-time.** Dikerjain begitu sesi WorkBuddy aktif.

---

## Yang bisa dilakukan bot

| Fitur | Cara pakai |
|---|---|
| **Chat biasa** | Ketik apa aja, dijawab `gpt-6.1-sol` + web search |
| **Kirim gambar** | Kirim foto, bisa dikasih caption pertanyaan |
| **Kirim dokumen** | PDF, txt, md, csv, json, kode — maks 20 MB |
| **Antrean tugas** | `/task <tugas>` → dikerjain worker, hasil ke Telegram |
| **Cek antrean** | `/tasks` |
| **Ambil hasil** | `/result <id>` |
| **Batalkan** | `/cancel <id>` |
| **Tes LLM** | `/ping` |

---

## Perintah

| Perintah | Fungsi |
|---|---|
| `/start` | Sapa + reset riwayat |
| `/reset` | Hapus riwayat percakapan |
| `/status` | Model, endpoint, status key |
| `/ping` | Tes koneksi LLM |
| `/task <tugas>` | Masukin tugas ke antrean |
| `/tasks` | Lihat antrean |
| `/result <id>` | Ambil hasil tugas |
| `/cancel <id>` | Batalkan tugas pending |

---

## Environment variables

| Variable | Wajib | Default | Keterangan |
|---|---|---|---|
| `TELEGRAM_BOT_TOKEN` | ✅ | — | Dari BotFather |
| `ALLOWED_CHAT_IDS` | ✅ | — | Chat ID yang boleh pakai, pisah koma |
| `LLM_API_KEY` | ✅ | — | Key xingchiapi |
| `LLM_BASE_URL` | | `https://api.xingchiapi.com/v1` | |
| `LLM_MODEL` | | `gpt-6.1-sol` | |
| `LLM_USER_AGENT` | | `codex_cli_rs/0.50.0` | **Jangan diubah** — kunci whitelist |
| `QUEUE_API_TOKEN` | ✅ | — | Token buat worker akses antrean |
| `DB_PATH` | | `/data/queue.db` | Wajib di volume biar persist |
| `PORT` | | `8080` | Railway kasih otomatis |

---

## Deploy ke Railway

### 1. Volume buat database

**Ini wajib** — tanpa volume, antrean hilang tiap redeploy.

- Service → **Settings** → **Volumes** → **Add Volume**
- Mount path: `/data`

### 2. Environment variables

Tab **Variables** → **Raw Editor**:

```
TELEGRAM_BOT_TOKEN=<token dari BotFather>
ALLOWED_CHAT_IDS=<chat id lo>
LLM_API_KEY=<key xingchiapi>
LLM_BASE_URL=https://api.xingchiapi.com/v1
LLM_MODEL=gpt-6.1-sol
LLM_USER_AGENT=codex_cli_rs/0.50.0
QUEUE_API_TOKEN=<bikin random, misal: openssl rand -hex 24>
DB_PATH=/data/queue.db
```

### 3. Domain publik

Queue API butuh domain biar worker bisa akses:

- Service → **Settings** → **Networking** → **Generate Domain**
- Catat URL-nya, misal `prabowo-telegram-bot-production.up.railway.app`

### 4. Cek jalan

```
curl https://<domain-lo>/health
```

Harus balas `{"ok":true,"stats":{}}`.

---

## Cara ngerjain tugas dari WorkBuddy

Di sesi WorkBuddy, jalanin worker:

```bash
cd /workspace/telegram-bot
export MODE=remote
export QUEUE_API_URL=https://<domain-railway-lo>
export QUEUE_API_TOKEN=<token yang lo set di Railway>
export TELEGRAM_BOT_TOKEN=<token bot>
export LLM_API_KEY=<key xingchiapi>
python worker.py --once --limit 5
```

Atau cek antrean dulu tanpa ngerjain:

```bash
python worker.py --status
```

**Alurnya:**

1. Lo kirim `/task bikin script python buat rename file` di Telegram
2. Bot balas `Masuk antrean. ID: #3`
3. Lo buka WorkBuddy, bilang "kerjain antrean"
4. Prabowo jalanin worker → ambil tugas → kerjain → kirim hasil ke Telegram
5. Lo dapat notif `✅ #3 selesai` + isi hasilnya di HP

---

## Troubleshooting

| Gejala | Penyebab | Solusi |
|---|---|---|
| `queue api disabled` | `QUEUE_API_TOKEN` kosong | Isi di Railway Variables |
| `401 unauthorized` | Token worker ≠ token Railway | Samain |
| Antrean hilang setelah redeploy | Volume belum dipasang | Settings → Volumes → mount `/data` |
| Tugas nyangkut `running` | Worker mati di tengah jalan | Otomatis balik ke `pending` setelah 30 menit |
| `client_not_allowed` | `LLM_USER_AGENT` diubah | Kembalikan ke `codex_cli_rs/0.50.0` |
| `chat_completions_disabled` | Pakai endpoint lama | Harus `/v1/responses` |
| Bot diem aja | Deploy crash | Cek log Deployments |

---

## Batasan yang perlu lo tau

| Batasan | Sebab |
|---|---|
| Tugas nggak real-time | Worker cuma jalan pas sesi WorkBuddy aktif |
| Nggak bisa voice note | xingchiapi nggak punya endpoint audio (404 semua) |
| Cuma 1 model | Provider cuma punya `gpt-6.1-sol`, nggak ada fallback |
| File maks 20 MB | Batas Bot API Telegram |
| Isi dokumen dipotong 60.000 char | Biar konteks nggak jebol |

---

## Catatan jujur soal xingchiapi

Namanya "公益站" (situs amal). Model bisnis begini biasanya relay atau akun patungan. Risikonya: bisa mati tiba-tiba, key kebaca admin, rate limit ketat.

Buat kerja pribadi oke. Jangan taruh data sensitif, jangan simpan duit banyak di sana.
