# Deploy ulang (Railway)

## Kondisi sekarang

| Item | Status |
|---|---|
| Kode terbaru (SubQ) | ✅ sudah di GitHub `master` (commit `5a0eb07`) |
| Railway service | ❌ `prabowo-telegram-bot-production.up.railway.app` balas **404 Application not found** — service-nya nggak ada / udah dihapus |
| Key SubQ | ❌ belum ada di mana pun |
| Key Telegram | ❌ nggak bisa gua baca dari sini |

Artinya: bukan cuma soal key. **Service-nya sendiri udah nggak hidup**, jadi mau diisi key apa pun dia tetap nggak jalan.

---

## Yang harus lo lakuin (urutannya penting)

### 1. Ambil 3 nilai ini

| Nilai | Dari mana |
|---|---|
| `TELEGRAM_BOT_TOKEN` | Chat @BotFather → `/mybots` → pilih bot → **API Token** |
| `LLM_API_KEY` | [console.subq.ai/api-keys](https://console.subq.ai/api-keys) → Create key (formatnya `sk-...`) |
| `ALLOWED_CHAT_IDS` | Chat ID lo. Kalau lupa: deploy dulu tanpa ini, kirim apa aja ke bot, dia bales ID lo |

### 2. Bikin service Railway baru

1. [railway.com/new](https://railway.com/new) → **Deploy from GitHub repo** → `dikadion55-cmd/prabowo-telegram-bot`
2. Railway otomatis baca `Dockerfile` (nggak perlu setting build/start apa pun)
3. Tab **Variables** → **Raw Editor** → paste:

```
TELEGRAM_BOT_TOKEN=...
ALLOWED_CHAT_IDS=...
LLM_API_KEY=...
LLM_BASE_URL=https://api.subq.ai/v1
LLM_MODEL=subq-savant-1.4
REASONING_EFFORT=high
WEB_SEARCH=1
```

4. **Deploy** → tunggu sampai log-nya gini:

```
prabowo-bot - INFO - start bot | model=subq-savant-1.4 | endpoint=https://api.subq.ai/v1/responses | web_search=True
telegram.ext.Application - INFO - Application started
```

### 3. Tes

- Kirim `/status` → harus `API key: ada`, `Mode: real-time`
- Kirim `/ping` → harus `LLM hidup (x.xs). Balasan: ok`
- Kalau balas `Akses ditolak. Chat ID lo: 123...` → masukin angka itu ke `ALLOWED_CHAT_IDS`, redeploy

---

## Kalau mau gua yang deploy

Gua udah punya Railway CLI di sandbox, tapi belum login. Dua pilihan:

**A. Login lewat kode** — gua jalanin `railway login`, lo buka [railway.com/activate](https://railway.com/activate) dan masukin kode 8 karakter yang gua kasih. Setelah itu gua bisa bikin service, set env var, dan baca log deploy langsung dari sini.

**B. Lo bikin sendiri** — ikutin langkah 2 di atas, nanti kalau ada error tinggal copy log-nya ke sini.

Cara A lebih enak karena gua bisa langsung lihat log kalau crash, tanpa lo bolak-balik copy-paste.

---

## Sebelum deploy: cek lokal

```bash
bash preflight.sh
```

Ngecek file wajib, sintaks Python, env var yang kosong, dan nembak `/responses` beneran buat mastiin key + model valid. Output terakhir: `SIAP DEPLOY` atau daftar yang kurang.

---

## Hal yang sering bikin gagal

| Gejala di log | Artinya |
|---|---|
| `Conflict: terminated by other getUpdates` | Ada instance lain pakai token yang sama. Matiin bot lokal / service Railway lama |
| `401 invalid_api_key` | Key SubQ salah, atau ke-copy pakai spasi/newline |
| `404 Application not found` | Service nggak ada — bikin baru, jangan andelin URL lama |
| `KeyError: 'TELEGRAM_BOT_TOKEN'` | Env var belum di-set di service yang lagi jalan |
| `400 unsupported_value` di `reasoning.effort` | Jangan set `none`; pakai `low` / `high` / `max` |
| Deploy sukses tapi bot diem | Log-nya nggak ada `Application started` → crash di startup, lihat stack trace di atasnya |
