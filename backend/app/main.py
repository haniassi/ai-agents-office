"""HTTP + WebSocket API, and the 3D office page.

Run from the backend/ folder:
    uvicorn app.main:app --reload
then open http://localhost:8000
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from .config import settings
from .office import Office

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
OFFICE_PAGE = Path(__file__).resolve().parents[2] / "office" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    office = Office(settings)
    app.state.office = office
    await office.start()
    yield
    await office.stop()


app = FastAPI(title="AI Agents Office", version="1.0.0", lifespan=lifespan)


def _office(_: object = None) -> Office:
    return app.state.office


@app.get("/", include_in_schema=False)
def office_page() -> FileResponse:
    return FileResponse(OFFICE_PAGE)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "claude": settings.has_claude}


@app.get("/api/state")
def state() -> dict:
    office = _office(app)
    return {
        "agents": [
            {
                "id": aid,
                "name": a.name,
                "tier": a.tier.value,
                "on_break": a.on_break,
                "last_report": a.last_report.summary if a.last_report else None,
            }
            for aid, a in office.everyone.items()
        ],
        "costs": office.ledger.snapshot(),
        "brief": office.director.last_brief,
    }


@app.get("/api/costs")
def costs() -> dict:
    return _office(app).ledger.snapshot()


@app.post("/api/agents/{agent_id}/run")
async def run_agent(agent_id: str) -> dict:
    office = _office(app)
    if agent_id not in office.everyone:
        raise HTTPException(404, f"Unknown agent {agent_id!r}")
    report = await office.run_agent(agent_id)
    return {"agent": agent_id, "report": report.summary if report else None}


@app.post("/api/brief")
async def brief() -> dict:
    report = await _office(app).daily_brief()
    return {"brief": report.summary if report else None}


@app.websocket("/ws")
async def events(ws: WebSocket) -> None:
    office: Office = ws.app.state.office
    await ws.accept()
    queue = office.bus.subscribe()
    try:
        await ws.send_json(
            {
                "type": "snapshot",
                "costs": office.ledger.snapshot(),
                "events": [e.to_json() for e in office.bus.history[-40:]],
            }
        )
        while True:
            event = await queue.get()
            await ws.send_json({"type": "event", "event": event.to_json(), "costs": office.ledger.snapshot()})
    except (WebSocketDisconnect, asyncio.CancelledError):
        pass
    finally:
        office.bus.unsubscribe(queue)
