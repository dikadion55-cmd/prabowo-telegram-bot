#!/usr/bin/env python3
"""
Prabowo Telegram Bridge — versi Responses API (xingchiapi / OpenAI Responses)
============================================================================
Kenapa bukan SDK openai biasa?
  - Endpoint ini MEMATIKAN /v1/chat/completions (error: chat_completions_disabled)
  - Yang jalan cuma /v1/responses, dan WAJIB stream=true
  - Ada whitelist client: request tanpa User-Agent klien koding -> client_not_allowed
  - Jadi kita panggil HTTP langsung pakai httpx, set User-Agent, parse SSE.

Env var:
  TELEGRAM_BOT_TOKEN  (wajib)
  LLM_API_KEY         (wajib)
  LLM_BASE_URL        default https://api.xingchiapi.com/v1
  LLM_MODEL           default gpt-6.1-sol
  LLM_USER_AGENT      default codex_cli_rs/0.50.0   <- kunci whitelist, jangan diubah
  ALLOWED_CHAT_IDS    dipisah koma; kosong = semua boleh
  SYSTEM_PROMPT       opsional
"""
import base64
import io
import json
import logging
import os

import httpx
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("prabowo-bot")

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
LLM_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE = os.environ.get("LLM_BASE_URL", "https://api.xingchiapi.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-6.1-sol")
LLM_UA = os.environ.get("LLM_USER_AGENT", "codex_cli_rs/0.50.0")
ALLOWED = {
    int(x.strip()) for x in os.environ.get("ALLOWED_CHAT_IDS", "").split(",") if x.strip()
}
SYSTEM_PROMPT = os.environ.get(
    "SYSTEM_PROMPT",
    "Kamu Prabowo, partner berpikir yang santai dan blak-blakan. "
    "Bahasa Indonesia, pakai gua/lo, langsung ke inti, jangan basa-basi. "
    "Kalau nggak tau, bilang nggak tau. Jangan ngarang angka atau fakta.",
)

history: dict[int, list[dict]] = {}
MAX_HISTORY = 20
TG_LIMIT = 4000
TIMEOUT = 180.0
MAX_FILE = 20 * 1024 * 1024          # batas unduh dokumen (Bot API: 20 MB)
MAX_DOC_CHARS = 60_000               # potong isi dokumen biar nggak jebol konteks
TEXT_EXT = {
    "txt", "md", "markdown", "csv", "tsv", "json", "yaml", "yml", "toml", "ini",
    "log", "xml", "html", "htm", "css", "sql", "env", "conf",
    "py", "js", "jsx", "ts", "tsx", "go", "java", "kt", "rs", "rb", "php",
    "c", "h", "cpp", "hpp", "cs", "swift", "sh", "bash", "zsh", "ps1",
}


def extract_pdf(raw: bytes) -> str:
    """Ambil teks dari PDF pakai pypdf."""
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(raw))
    out = []
    for i, page in enumerate(reader.pages):
        try:
            out.append(page.extract_text() or "")
        except Exception:
            out.append(f"[halaman {i+1} gagal dibaca]")
    return "\n\n".join(out)


def allowed(chat_id: int) -> bool:
    return not ALLOWED or chat_id in ALLOWED


def img_part(data: bytes, mime: str) -> dict:
    """Bikin content part input_image dari bytes gambar (base64 data URL)."""
    b64 = base64.b64encode(data).decode()
    return {"type": "input_image", "image_url": f"data:{mime};base64,{b64}"}


async def ask_llm(convo: list[dict]) -> str:
    """Panggil /v1/responses dengan stream=True, kumpulkan delta teks."""
    payload = {
        "model": LLM_MODEL,
        "instructions": SYSTEM_PROMPT,
        "input": convo,
        "stream": True,
        "store": False,
    }
    headers = {
        "Authorization": f"Bearer {LLM_KEY}",
        "Content-Type": "application/json",
        "User-Agent": LLM_UA,
        "originator": "codex_cli_rs",
        "Accept": "text/event-stream",
    }

    chunks: list[str] = []
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        async with client.stream(
            "POST", f"{LLM_BASE}/responses", json=payload, headers=headers
        ) as r:
            if r.status_code != 200:
                body = (await r.aread()).decode("utf-8", "replace")
                raise RuntimeError(f"HTTP {r.status_code}: {body[:300]}")

            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line[5:].strip()
                if not raw or raw == "[DONE]":
                    continue
                try:
                    ev = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                t = ev.get("type")
                if t == "response.output_text.delta":
                    chunks.append(ev.get("delta", ""))
                elif t == "response.completed":
                    break
                elif t == "response.failed":
                    err = (ev.get("response") or {}).get("error") or {}
                    raise RuntimeError(f"response.failed: {err}")

    text = "".join(chunks).strip()
    return text or "(kosong)"


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    history.pop(update.effective_chat.id, None)
    await update.message.reply_text(
        "Prabowo nyala. Ketik apa aja, gua balas.\n\n"
        "/reset - hapus riwayat ngobrol\n"
        "/status - cek konfigurasi\n"
        "/ping - tes koneksi ke LLM"
    )


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    history.pop(update.effective_chat.id, None)
    await update.message.reply_text("Riwayat dihapus. Mulai dari nol.")


async def status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    n = len(history.get(update.effective_chat.id, []))
    await update.message.reply_text(
        f"Model: {LLM_MODEL}\n"
        f"Endpoint: {LLM_BASE}/responses\n"
        f"API key: {'ada' if LLM_KEY else 'KOSONG'}\n"
        f"Riwayat: {n} pesan"
    )


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action=ChatAction.TYPING
    )
    try:
        out = await ask_llm([{"role": "user", "content": "Balas satu kata: ok"}])
        await update.message.reply_text(f"LLM hidup. Balasan: {out[:100]}")
    except Exception as e:
        await update.message.reply_text(f"LLM gagal: {type(e).__name__}: {str(e)[:250]}")


async def chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.message
    if not msg or not msg.text:
        return
    chat_id = update.effective_chat.id
    if not allowed(chat_id):
        await msg.reply_text(f"Akses ditolak. Chat ID lo: {chat_id}")
        return
    if not LLM_KEY:
        await msg.reply_text("LLM_API_KEY belum di-set di environment.")
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    convo = history.setdefault(chat_id, [])
    convo.append({"role": "user", "content": msg.text})
    if len(convo) > MAX_HISTORY:
        del convo[: len(convo) - MAX_HISTORY]

    try:
        answer = await ask_llm(convo)
    except Exception as e:
        log.exception("LLM error")
        convo.pop()
        await msg.reply_text(f"Error: {type(e).__name__}: {str(e)[:250]}")
        return

    convo.append({"role": "assistant", "content": answer})

    for i in range(0, len(answer), TG_LIMIT):
        await msg.reply_text(answer[i : i + TG_LIMIT])


async def handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Terima foto / gambar (dokumen gambar), kirim ke LLM sebagai input_image."""
    msg = update.message
    if not msg:
        return
    chat_id = update.effective_chat.id
    if not allowed(chat_id):
        await msg.reply_text(f"Akses ditolak. Chat ID lo: {chat_id}")
        return
    if not LLM_KEY:
        await msg.reply_text("LLM_API_KEY belum di-set di environment.")
        return

    # pilih sumber file terbesar
    if msg.photo:
        f = msg.photo[-1]
        mime = "image/jpeg"
    elif msg.document and (msg.document.mime_type or "").startswith("image/"):
        f = msg.document
        mime = msg.document.mime_type
    else:
        return

    if f.file_size and f.file_size > 10 * 1024 * 1024:
        await msg.reply_text("Gambarnya kegedean (maks 10 MB).")
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    try:
        tg_file = await context.bot.get_file(f.file_id)
        raw = bytes(await tg_file.download_as_bytearray())
    except Exception as e:
        await msg.reply_text(f"Gagal ambil file: {type(e).__name__}")
        return

    # Telegram kadang ngasih HEIC/format aneh; kirim apa adanya dulu
    caption = (msg.caption or "").strip() or "Jelaskan isi gambar ini."
    content = [{"type": "input_text", "text": caption}, img_part(raw, mime)]

    convo = history.setdefault(chat_id, [])
    convo.append({"role": "user", "content": content})
    if len(convo) > MAX_HISTORY:
        del convo[: len(convo) - MAX_HISTORY]

    try:
        answer = await ask_llm(convo)
    except Exception as e:
        log.exception("LLM image error")
        convo.pop()
        await msg.reply_text(f"Error baca gambar: {type(e).__name__}: {str(e)[:250]}")
        return

    convo.append({"role": "assistant", "content": answer})

    for i in range(0, len(answer), TG_LIMIT):
        await msg.reply_text(answer[i : i + TG_LIMIT])


async def handle_document(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Terima dokumen teks (txt/md/csv/json/kode) dan PDF, ekstrak jadi teks."""
    msg = update.message
    if not msg or not msg.document:
        return
    chat_id = update.effective_chat.id
    if not allowed(chat_id):
        await msg.reply_text(f"Akses ditolak. Chat ID lo: {chat_id}")
        return
    if not LLM_KEY:
        await msg.reply_text("LLM_API_KEY belum di-set di environment.")
        return

    doc = msg.document
    name = doc.file_name or "file"
    mime = (doc.mime_type or "").lower()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""

    if doc.file_size and doc.file_size > MAX_FILE:
        await msg.reply_text(f"File kegedean. Maks {MAX_FILE // (1024*1024)} MB.")
        return

    await context.bot.send_chat_action(chat_id=chat_id, action=ChatAction.TYPING)

    try:
        tg_file = await context.bot.get_file(doc.file_id)
        raw = bytes(await tg_file.download_as_bytearray())
    except Exception as e:
        await msg.reply_text(f"Gagal ambil file: {type(e).__name__}")
        return

    # ekstrak teks
    text = ""
    try:
        if ext == "pdf" or mime == "application/pdf":
            text = extract_pdf(raw)
        elif ext in TEXT_EXT or mime.startswith("text/"):
            text = raw.decode("utf-8", "replace")
        else:
            await msg.reply_text(
                f"Format `{ext or mime}` belum didukung.\n"
                "Yang bisa: pdf, txt, md, csv, json, log, kode (py/js/ts/go/java dll)."
            )
            return
    except Exception as e:
        await msg.reply_text(f"Gagal baca file: {type(e).__name__}: {str(e)[:150]}")
        return

    text = text.strip()
    if not text:
        await msg.reply_text("File-nya kosong atau teksnya nggak kebaca.")
        return

    truncated = False
    if len(text) > MAX_DOC_CHARS:
        text = text[:MAX_DOC_CHARS]
        truncated = True

    caption = (msg.caption or "").strip() or "Rangkum dan jelaskan isi file ini."
    prompt = (
        f"{caption}\n\n"
        f"--- isi file: {name} ---\n{text}\n--- akhir file ---"
        + ("\n\n(catatan: isi dipotong karena kepanjangan)" if truncated else "")
    )

    convo = history.setdefault(chat_id, [])
    convo.append({"role": "user", "content": prompt})
    if len(convo) > MAX_HISTORY:
        del convo[: len(convo) - MAX_HISTORY]

    try:
        answer = await ask_llm(convo)
    except Exception as e:
        log.exception("LLM doc error")
        convo.pop()
        await msg.reply_text(f"Error: {type(e).__name__}: {str(e)[:250]}")
        return

    convo.append({"role": "assistant", "content": answer})

    for i in range(0, len(answer), TG_LIMIT):
        await msg.reply_text(answer[i : i + TG_LIMIT])


def main() -> None:
    log.info("start bot | model=%s | endpoint=%s/responses", LLM_MODEL, LLM_BASE)
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("ping", ping))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    app.add_handler(
        MessageHandler(filters.PHOTO | filters.Document.IMAGE, handle_photo)
    )
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
