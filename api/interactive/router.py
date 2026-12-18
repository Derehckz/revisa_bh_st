"""Rutas REST y WebSocket para sesiones interactivas."""
from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, WebSocket, WebSocketDisconnect

from api import security
from api.interactive import runner, sessions

router = APIRouter(prefix="/operations/interactive", tags=["operations-interactive"])

_INTERACTIVE_STAGES = set(range(0, 11))


def _validate_api_key_query(api_key: str | None) -> None:
    keys = security.get_api_keys()
    if not keys:
        raise HTTPException(status_code=503, detail="API key no configurada")
    if not security.key_valida(api_key, keys):
        raise HTTPException(status_code=401, detail="API key inválida")


@router.post("/stages/{stage_num}/sessions")
def create_interactive_session(
    stage_num: int,
    payload: dict[str, Any],
    _: None = Depends(security.require_api_key),
) -> dict:
    if stage_num not in _INTERACTIVE_STAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Etapa {stage_num} no tiene sesión interactiva.",
        )
    try:
        meta = sessions.create_session(stage_num, payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    session_id = meta["id"]
    sessions.submit_executor(lambda: runner.run_session(session_id, stage_num))

    return meta


@router.get("/stages/{stage_num}/latest")
def latest_interactive_session(
    stage_num: int,
    year: int = Query(...),
    month: str = Query(...),
    _: None = Depends(security.require_api_key),
) -> dict:
    if stage_num not in _INTERACTIVE_STAGES:
        raise HTTPException(
            status_code=400,
            detail=f"Etapa {stage_num} no tiene sesión interactiva.",
        )
    meta = sessions.latest_session(stage_num, year, month)
    if not meta:
        return {"session": None, "events": []}
    return {"session": meta, "events": sessions.load_events(str(meta["id"]))}


@router.get("/sessions/{session_id}")
def get_interactive_session(
    session_id: str = Path(..., pattern=security.ID_PATTERN),
    _: None = Depends(security.require_api_key),
) -> dict:
    meta = sessions.get_session(session_id)
    if not meta:
        raise HTTPException(status_code=404, detail="Sesión no encontrada")
    return meta


@router.post("/sessions/{session_id}/cancel")
def cancel_interactive_session(
    session_id: str = Path(..., pattern=security.ID_PATTERN),
    _: None = Depends(security.require_api_key),
) -> dict:
    try:
        return sessions.cancel_session(session_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Sesión no encontrada") from exc


@router.websocket("/sessions/{session_id}/stream")
async def session_stream(
    websocket: WebSocket,
    session_id: str,
    api_key: str | None = Query(default=None),
    last_seq: int = Query(default=0),
) -> None:
    _validate_api_key_query(api_key)
    if not security.is_valid_id(session_id):
        await websocket.close(code=1008)
        return
    try:
        session = sessions.get_live_session(session_id)
    except KeyError:
        # Cerrar antes de accept() hace que el navegador vea 403 y reintente sin parar.
        message = "La sesión se cortó al reiniciar el servidor. Vuelve a ejecutar el paso."
        sessions.fail_orphan_session(session_id, message)
        await websocket.accept()
        await websocket.send_json(
            {
                "v": 1,
                "session_id": session_id,
                "seq": int(last_seq) + 1,
                "ts": datetime.now(UTC).isoformat(),
                "type": "session.failed",
                "payload": {"message": message},
            }
        )
        await websocket.close()
        return

    await websocket.accept()
    bus = session["bus"]
    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def on_event(event: dict[str, Any]) -> None:
        loop.call_soon_threadsafe(queue.put_nowait, event)

    bus.subscribe(on_event)
    for ev in bus.events_since(last_seq):
        await websocket.send_json(ev)

    async def pump_out() -> None:
        while True:
            event = await queue.get()
            await websocket.send_json(event)

    pump_task = asyncio.create_task(pump_out())
    try:
        while True:
            raw = await websocket.receive_text()
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if msg.get("type") == "prompt.response":
                payload = msg.get("payload") or msg
                bus.deliver_response(
                    str(payload.get("prompt_id", "")),
                    str(payload.get("action", "reject")),
                    payload.get("value"),
                )
            elif msg.get("type") == "session.cancel":
                bus.cancel()
    except WebSocketDisconnect:
        pass
    finally:
        bus.unsubscribe(on_event)
        pump_task.cancel()
