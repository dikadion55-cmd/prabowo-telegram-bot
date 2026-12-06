#!/usr/bin/env python3
"""
Entry point produksi: jalanin bot Telegram (polling) + Queue API (uvicorn)
dalam satu proses. Dipakai di Railway.

Bot polling jalan di thread terpisah, uvicorn di thread utama.
Keduanya pakai SQLite yang sama (WAL mode, aman buat multi-thread).
"""
import asyncio
import logging
import os
import threading

import uvicorn

import main as bot_main

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("runner")


def run_api(port: int) -> None:
    uvicorn.run(
        "queue_api:app",
        host="0.0.0.0",
        port=port,
        log_level="info",
        access_log=False,
    )


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    bot_main.db.init()

    t = threading.Thread(target=run_api, args=(port,), daemon=True)
    t.start()
    log.info("queue api jalan di port %s", port)

    # bot polling di thread utama
    bot_main.main()


if __name__ == "__main__":
    main()
