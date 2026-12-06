#!/usr/bin/env python3
"""
Worker antrean tugas — jalan di sisi Prabowo (WorkBuddy), bukan di Railway.

Alur:
  1. Ambil tugas pending dari DB antrean (Railway)
  2. Kerjain pakai LLM (web search aktif)
  3. Kirim hasil ke Telegram lo
  4. Tandai done di DB

Dua mode akses DB:
  - MODE=remote  : lewat HTTP API di bot Railway (butuh QUEUE_API_URL + QUEUE_API_TOKEN)
  - MODE=local   : langsung SQLite (buat tes lokal)

Pakai:
  python worker.py --once            # kerjain semua pending sekali jalan
  python worker.py --status          # lihat isi antrean
  python worker.py --limit 3 --once  # maksimal 3 tugas
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

WORKER_ID = os.environ.get("WORKER_ID", "prabowo-workbuddy")
MODE = os.environ.get("MODE", "local")
API_URL = os.environ.get("QUEUE_API_URL", "").rstrip("/")
API_TOKEN = os.environ.get("QUEUE_API_TOKEN", "")
TG_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
LLM_KEY = os.environ.get("LLM_API_KEY", "")
LLM_BASE = os.environ.get("LLM_BASE_URL", "https://api.xingchiapi.com/v1").rstrip("/")
LLM_MODEL = os.environ.get("LLM_MODEL", "gpt-6.1-sol")
LLM_UA = os.environ.get("LLM_USER_AGENT", "codex_cli_rs/0.50.0")


# ---------------------------------------------------------------- transport
def api(path: str, payload: dict | None = None, method: str = "GET"):
    url = f"{API_URL}{path}"
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Authorization": f"Bearer {API_TOKEN}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def db_claim(limit: int) -> list[dict]:
    if MODE == "remote":
        return api("/claim", {"worker": WORKER_ID, "limit": limit}, "POST").get("tasks", [])
    import db
    db.init()
    db.requeue_stale(30)
    return db.claim(WORKER_ID, limit)


def db_finish(tid: int, result: str | None, error: str | None) -> None:
    if MODE == "remote":
        api(f"/finish/{tid}", {"result": result, "error": error}, "POST")
    else:
        import db
        db.finish(tid, result, error)


def db_stats() -> dict:
    if MODE == "remote":
        return api("/stats")
    import db
    db.init()
    return db.stats()


def db_list(status: str | None = None) -> list[dict]:
    if MODE == "remote":
        q = f"?status={status}" if status else ""
        return api(f"/list{q}").get("tasks", [])
    import db
    db.init()
    return db.list_tasks(status=status, limit=20)


# ---------------------------------------------------------------- LLM
def ask_llm(prompt: str, use_search: bool = True) -> str:
    payload = {
        "model": LLM_MODEL,
        "instructions": (
            "Kamu Prabowo, partner kerja yang blak-blakan. Bahasa Indonesia santai, pakai gua/lo. "
            "Kerjain tugas yang dikasih sampai tuntas dan konkret. "
            "Kalau butuh data terbaru, pakai web search. "
            "Jangan ngarang angka, harga, atau fakta — kalau nggak tau, bilang nggak tau."
        ),
        "input": prompt,
        "stream": True,
        "store": False,
    }
    if use_search:
        payload["tools"] = [{"type": "web_search"}]

    req = urllib.request.Request(
        f"{LLM_BASE}/responses",
        data=json.dumps(payload).encode(),
        headers={
            "Authorization": f"Bearer {LLM_KEY}",
            "Content-Type": "application/json",
            "User-Agent": LLM_UA,
            "Accept": "text/event-stream",
        },
    )
    chunks: list[str] = []
    with urllib.request.urlopen(req, timeout=300) as r:
        for line in r:
            s = line.decode("utf-8", "replace").strip()
            if not s.startswith("data:"):
                continue
            raw = s[5:].strip()
            if raw in ("", "[DONE]"):
                continue
            try:
                ev = json.loads(raw)
            except json.JSONDecodeError:
                continue
            t = ev.get("type", "")
            if t == "response.output_text.delta":
                chunks.append(ev.get("delta", ""))
            elif t == "response.completed":
                break
            elif t == "response.failed":
                err = (ev.get("response") or {}).get("error") or {}
                raise RuntimeError(f"LLM gagal: {err}")
    return "".join(chunks).strip() or "(kosong)"


# ---------------------------------------------------------------- Telegram
def tg_send(chat_id: int, text: str) -> None:
    if not TG_TOKEN:
        print("[tg] TELEGRAM_BOT_TOKEN kosong, skip kirim")
        return
    for i in range(0, len(text), 4000):
        part = text[i : i + 4000]
        data = urllib.parse.urlencode({"chat_id": chat_id, "text": part}).encode()
        try:
            urllib.request.urlopen(
                f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage", data=data, timeout=30
            )
        except Exception as e:
            print(f"[tg] gagal kirim: {e}")


# ---------------------------------------------------------------- main
def run(limit: int) -> int:
    tasks = db_claim(limit)
    if not tasks:
        print("Antrean kosong.")
        return 0

    for t in tasks:
        tid, chat_id, prompt = t["id"], t["chat_id"], t["prompt"]
        print(f"\n=== #{tid} | chat {chat_id} ===")
        print(prompt[:200])
        tg_send(chat_id, f"⚙️ Ngerjain #{tid}...\n\n{prompt[:300]}")
        started = time.time()
        try:
            answer = ask_llm(prompt)
            db_finish(tid, result=answer, error=None)
            dur = int(time.time() - started)
            tg_send(chat_id, f"✅ #{tid} selesai ({dur}s)\n\n{answer}")
            print(f"selesai dalam {dur}s, {len(answer)} char")
        except Exception as e:
            msg = f"{type(e).__name__}: {str(e)[:400]}"
            db_finish(tid, result=None, error=msg)
            tg_send(chat_id, f"❌ #{tid} gagal\n\n{msg}")
            print(f"GAGAL: {msg}")
    return len(tasks)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="kerjain sekali lalu keluar")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--status", action="store_true", help="lihat antrean")
    a = ap.parse_args()

    if a.status:
        print("stats:", db_stats())
        for t in db_list():
            print(f"#{t['id']} [{t['status']}] {t['prompt'][:70]}")
        return

    n = run(a.limit)
    print(f"\ntotal diproses: {n}")
    print("stats:", db_stats())


if __name__ == "__main__":
    main()
