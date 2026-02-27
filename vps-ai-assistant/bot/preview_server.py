"""
Сервер превью - простой HTTP сервер для просмотра результатов
Запускается на порту 8080, проксирует запросы к Next.js dev серверу
"""

import os
import asyncio
import logging
import json
from pathlib import Path
from datetime import datetime

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

logger = logging.getLogger(__name__)

PROJECTS_DIR = os.getenv("PROJECTS_DIR", "/var/ai-assistant/projects")
LOG_DIR = os.getenv("LOG_DIR", "/var/log/ai-assistant")

app = FastAPI(title="AI Assistant Preview Server")

# WebSocket клиенты для live reload
_ws_clients: list[WebSocket] = []


@app.get("/")
async def root():
    """Статус сервера"""
    return JSONResponse({
        "status": "running",
        "timestamp": datetime.now().isoformat(),
        "projects_dir": PROJECTS_DIR,
    })


@app.get("/status")
async def status():
    """Детальный статус"""
    projects = []
    projects_path = Path(PROJECTS_DIR)
    if projects_path.exists():
        for d in projects_path.iterdir():
            if d.is_dir() and (d / "context.json").exists():
                with open(d / "context.json") as f:
                    ctx = json.load(f)
                projects.append({
                    "id": d.name,
                    "name": ctx.get("name"),
                    "updated_at": ctx.get("updated_at"),
                })

    return JSONResponse({
        "status": "ok",
        "projects": projects,
        "timestamp": datetime.now().isoformat(),
    })


@app.websocket("/ws/reload")
async def websocket_reload(websocket: WebSocket):
    """WebSocket для live reload"""
    await websocket.accept()
    _ws_clients.append(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        _ws_clients.remove(websocket)


@app.post("/notify/reload")
async def notify_reload(data: dict = None):
    """Уведомляет все клиенты о перезагрузке"""
    message = json.dumps({"type": "reload", "timestamp": datetime.now().isoformat()})
    disconnected = []
    for ws in _ws_clients:
        try:
            await ws.send_text(message)
        except Exception:
            disconnected.append(ws)
    for ws in disconnected:
        _ws_clients.remove(ws)
    return JSONResponse({"notified": len(_ws_clients)})


@app.get("/logs")
async def get_logs(lines: int = 50):
    """Последние строки лога бота"""
    log_file = Path(LOG_DIR) / "bot.log"
    if not log_file.exists():
        return JSONResponse({"logs": []})

    with open(log_file) as f:
        all_lines = f.readlines()
        return JSONResponse({"logs": all_lines[-lines:]})


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    uvicorn.run(app, host="0.0.0.0", port=8080, log_level="warning")
