"""What the app is using right now, for the header: memory of its processes, and Trash."""
import os
from pathlib import Path
from typing import Any

import psutil
from fastapi import APIRouter, Depends
from sqlmodel import Session, func, select

from app.db import get_session
from app.models import ChatSession

router = APIRouter(prefix="/system", tags=["system"])
FRONTEND = str(Path(__file__).resolve().parents[3] / "frontend")


def _rss(p: psutil.Process) -> int:
    try:
        return p.memory_info().rss
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return 0


def _cmd(p: psutil.Process) -> str:
    try:
        return " ".join(p.cmdline())
    except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
        return ""


def memory_parts() -> list[dict[str, Any]]:
    """Resident memory (RAM in use) of the app's processes:
    - the backend: this process, plus the --reload watcher that started it;
    - helpers it started (e.g. MCP data-source servers);
    - the frontend dev server (npm run dev / vite), if it's running from this app's folder."""
    me = psutil.Process(os.getpid())
    backend = _rss(me)
    try:
        parent = me.parent()
        if parent and "uvicorn" in _cmd(parent):  # the --reload watcher
            backend += _rss(parent)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        pass
    try:
        kids = me.children(recursive=True)
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        kids = []
    parts = [{"label": "Backend", "bytes": backend}]
    helpers = sum(_rss(k) for k in kids)
    if helpers:
        parts.append({"label": f"Helpers it started ({len(kids)})", "bytes": helpers})
    seen = {me.pid, *(k.pid for k in kids)}
    dev = 0
    for p in psutil.process_iter():
        if p.pid in seen:
            continue
        cmd = _cmd(p)
        if "vite" in cmd or ("npm" in cmd and "dev" in cmd):
            try:
                cwd = p.cwd()
            except (psutil.NoSuchProcess, psutil.AccessDenied, OSError):
                cwd = ""
            if cwd.startswith(FRONTEND):
                dev += _rss(p)
    if dev:
        parts.append({"label": "Frontend dev server", "bytes": dev})
    return parts


@router.get("/status")
def status(db: Session = Depends(get_session)) -> dict[str, Any]:
    parts = memory_parts()
    trash = db.exec(select(func.count()).select_from(ChatSession).where(ChatSession.deleted_at != None)).one()  # noqa: E711
    return {"memory": {"total": sum(p["bytes"] for p in parts), "parts": parts,
                       "system_total": psutil.virtual_memory().total},
            "trash": {"sessions": trash}}
