#!/usr/bin/env python3
"""
Queue API — HTTP kecil buat worker (WorkBuddy) ngambil & nyelesain tugas.
Jalan bareng bot di proses yang sama (uvicorn + telegram polling).

Auth: header Authorization: Bearer <QUEUE_API_TOKEN>
Kalau QUEUE_API_TOKEN kosong, API dimatikan (biar nggak kebuka publik).
"""
import os

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel

import db

QUEUE_TOKEN = os.environ.get("QUEUE_API_TOKEN", "")

app = FastAPI(title="Prabowo Queue API", docs_url=None, redoc_url=None)


def auth(authorization: str = Header(default="")):
    if not QUEUE_TOKEN:
        raise HTTPException(503, "queue api disabled: QUEUE_API_TOKEN kosong")
    if authorization != f"Bearer {QUEUE_TOKEN}":
        raise HTTPException(401, "unauthorized")
    return True


class ClaimIn(BaseModel):
    worker: str = "unknown"
    limit: int = 1


class FinishIn(BaseModel):
    result: str | None = None
    error: str | None = None


@app.on_event("startup")
def _init():
    db.init()


@app.get("/")
def root():
    return {"ok": True, "service": "prabowo-queue", "db": db.DB_PATH}


@app.get("/health")
def health():
    return {"ok": True, "stats": db.stats()}


@app.get("/stats", dependencies=[Depends(auth)])
def stats():
    return db.stats()


@app.get("/list", dependencies=[Depends(auth)])
def list_tasks(status: str | None = None, limit: int = 20):
    return {"tasks": db.list_tasks(status=status, limit=limit)}


@app.post("/claim", dependencies=[Depends(auth)])
def claim(body: ClaimIn):
    db.requeue_stale(30)
    return {"tasks": db.claim(body.worker, max(1, min(body.limit, 20)))}


@app.post("/finish/{task_id}", dependencies=[Depends(auth)])
def finish(task_id: int, body: FinishIn):
    t = db.get(task_id)
    if not t:
        raise HTTPException(404, "task not found")
    db.finish(task_id, result=body.result, error=body.error)
    return {"ok": True, "task": db.get(task_id)}


@app.post("/add", dependencies=[Depends(auth)])
def add(chat_id: int, prompt: str):
    return {"id": db.add(chat_id, 0, prompt)}
