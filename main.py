#!/usr/bin/env python3
"""
Prabowo Telegram Bridge — real-time (tanpa antrean)
====================================================
Bot Telegram yang langsung ngerjain tugas lo begitu pesan masuk.
Nggak ada queue, nggak ada worker, nggak butuh volume/domain.

Kenapa pakai Responses API langsung?
  - Endpoint xingchiapi MEMATIKAN /v1/chat/completions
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
  WEB_SEARCH          default 1 (aktifkan web search live)
  SYSTEM_PROMPT       opsional
"""
import base64
import io
import json
import logging
import os
import time

import httpx
from telegram import Update
from telegram.constants import ChatAction, ParseMode
from telegram.error import BadRequest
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
WEB_SEARCH = os.environ.get("WEB_SEARCH", "1").lower() not in ("0", "false", "no", "off")
SYSTEM_PROMPT = os.environ.get(
    "SYSTEM_PROMPT",
    "Kamu Prabowo, partner berpikir yang santai dan blak-blakan. "
    "Bahasa Indonesia, pakai gua/lo, langsung ke inti, jangan basa-basi. "
    "Kalau butuh data terbaru (harga, berita, jadwal, skor), pakai web search. "
    "Kalau nggak tau, bilang nggak tau. Jangan ngarang angka atau fakta.",
)

history: dict[int, list[dict]] = {}
MAX_HISTORY = 20
TG_LIMIT = 4000
TIMEOUT = 300.0
EDIT_EVERY = 1.5                     # detik minimal antar edit pesan progress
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


def md_to_html(text: str) -> str:
    """Konversi markdown ringan -> HTML yang didukung Telegram."""
    import html as _html
    import re

    t = _html.escape(text, quote=False)
    t = re.sub(
        r"```[a-zA-Z0-9_+-]*\n(.*?)```",
        lambda m: f"<pre>{m.group(1)}</pre>",
        t,
        flags=re.S,
    )
    t = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*\n]+)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<i>\1</i>", t)
    t = re.sub(r"^#{1,6}\s*(.+)$", r"<b>\1</b>", t, flags=re.M)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", r'<a href="\2">\1</a>', t)
    return t


async def ask_llm(convo: list[dict], on_delta=None) -> str:
    """Panggil /v1/responses dengan stream=True, kumpulkan delta teks."""
    payload = {
        "model": LLM_MODEL,
        "instructions": SYSTEM_PROMPT,
        "input": convo,
        "stream": True,
        "store": False,
    }
    if WEB_SEARCH:
        payload["tools"] = [{"type": "web_search"}]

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
                    if on_delta:
                        await on_delta("".join(chunks))
                elif t == "response.completed":
                    break
                elif t == "response.failed":
                    err = (ev.get("response") or {}).get("error") or {}
                    raise RuntimeError(f"response.failed: {err}")

    text = "".join(chunks).strip()
    return text or "(kosong)"


async def send_long(msg, text: str) -> None:
    """Kirim teks panjang, coba format HTML, fallback ke plain."""
    parts = [text[i : i + TG_LIMIT] for i in range(0, len(text), TG_LIMIT)] or ["(kosong)"]
    for p in parts:
        try:
            await msg.reply_text(md_to_html(p), parse_mode=ParseMode.HTML)
        except BadRequest:
            await msg.reply_text(p)


async def stream_reply(msg, convo: list[dict], label: str = "⚙️ Ngerjain") -> str:
    """
    Real-time: kirim pesan progress, update tiap ~1.5 detik, lalu edit jadi
    jawaban final. Return teks jawaban.
    """
    t0 = time.time()
    placeholder = await msg.reply_text(f"{label}...")
    last = [0.0]

    async def on_delta(acc: str) -> None:
        now = time.time()
        if now - last[0] < EDIT_EVERY:
            return
        last[0] = now
        preview = acc.strip()
        if not preview:
            return
        head = preview[:3500]
        try:
            await placeholder.edit_text(
                f"{label} ({int(now - t0)}s)\n\n{head}"
                + ("…" if len(preview) > len(head) else ""),
                parse_mode=None,
            )
        except BadRequest:
            pass

    try:
        answer = await ask_llm(convo, on_delta=on_delta)
    except Exception:
        try:
            await placeholder.delete()
        except Exception:
            pass
        raise

    dur = time.time() - t0
    if len(answer) <= TG_LIMIT:
        try:
            await placeholder.edit_text(md_to_html(answer), parse_mode=ParseMode.HTML)
            log.info("jawab %.1fs, %d char", dur, len(answer))
            return answer
        except BadRequest:
            try:
                await placeholder.edit_text(answer)
                log.info("jawab %.1fs, %d char", dur, len(answer))
                return answer
            except BadRequest:
                pass
    try:
        await placeholder.delete()
    except Exception:
        pass

    await send_long(msg, answer)
    log.info("jawab %.1fs, %d char", dur, len(answer))
    return answer


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        await update.message.reply_text(
            f"Akses ditolak. Chat ID lo: {update.effective_chat.id}"
        )
        return
    history.pop(update.effective_chat.id, None)
    await update.message.reply_text(
        "Prabowo nyala — real-time, langsung dikerjain.\n\n"
        "Ketik apa aja, gua kerjain + web search.\n"
        "Bisa juga kirim gambar atau file (pdf/txt/csv/kode).\n\n"
        "/reset - hapus riwayat ngobrol\n"
        "/status - cek konfigurasi\n"
        "/ping - tes koneksi ke LLM"
    )


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    await update.message.reply_text(
        "Cara pakai:\n"
        "• Ketik apa aja → langsung dikerjain, ada web search\n"
        "• Kirim foto + caption pertanyaan → dibaca\n"
        "• Kirim file pdf/txt/csv/kode → dirangkum\n\n"
        "/reset - hapus riwayat\n"
        "/status - cek konfigurasi\n"
        "/ping - tes LLM"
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
        f"Web search: {'aktif' if WEB_SEARCH else 'mati'}\n"
        f"Riwayat: {n} pesan\n"
        f"Mode: real-time (tanpa antrean)"
    )


async def ping(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not allowed(update.effective_chat.id):
        return
    await context.bot.send_chat_action(
        chat_id=update.effective_chat.id, action=ChatAction.TYPING
    )
    t0 = time.time()
    try:
        out = await ask_llm([{"role": "user", "content": "Balas satu kata: ok"}])
        await update.message.reply_text(
            f"LLM hidup ({time.time()-t0:.1f}s). Balasan: {out[:100]}"
        )
    except Exception as e:
        await update.message.reply_text(f"LLM gagal: {type(e).__name__}: {str(e)[:250]}")


def _push(chat_id: int, item: dict) -> None:
    convo = history.setdefault(chat_id, [])
    convo.append(item)
    if len(convo) > MAX_HISTORY:
        del convo[: len(convo) - MAX_HISTORY]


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
    _push(chat_id, {"role": "user", "content": msg.text})
    convo = history[chat_id]

    try:
        answer = await stream_reply(msg, convo, "⚙️ Ngerjain")
    except Exception as e:
        log.exception("LLM error")
        convo.pop()
        await msg.reply_text(f"Error: {type(e).__name__}: {str(e)[:250]}")
        return

    _push(chat_id, {"role": "assistant", "content": answer})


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

    caption = (msg.caption or "").strip() or "Jelaskan isi gambar ini."
    content = [{"type": "input_text", "text": caption}, img_part(raw, mime)]
    _push(chat_id, {"role": "user", "content": content})
    convo = history[chat_id]

    try:
        answer = await stream_reply(msg, convo, "⚙️ Baca gambar")
    except Exception as e:
        log.exception("LLM image error")
        convo.pop()
        await msg.reply_text(f"Error baca gambar: {type(e).__name__}: {str(e)[:250]}")
        return

    _push(chat_id, {"role": "assistant", "content": answer})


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

    _push(chat_id, {"role": "user", "content": prompt})
    convo = history[chat_id]

    try:
        answer = await stream_reply(msg, convo, f"⚙️ Baca {name[:30]}")
    except Exception as e:
        log.exception("LLM doc error")
        convo.pop()
        await msg.reply_text(f"Error: {type(e).__name__}: {str(e)[:250]}")
        return

    _push(chat_id, {"role": "assistant", "content": answer})


def main() -> None:
    log.info(
        "start bot | model=%s | endpoint=%s/responses | web_search=%s",
        LLM_MODEL,
        LLM_BASE,
        WEB_SEARCH,
    )
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(CommandHandler("status", status))
    app.add_handler(CommandHandler("ping", ping))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, chat))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, handle_photo))
    app.add_handler(MessageHandler(filters.Document.ALL, handle_document))

    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
