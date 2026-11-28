"""试灯交接单专用接口：交接视图、领用/开试/交回/撤回动作。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services import service_for

trial_router = APIRouter(prefix="/api/lighting-trial", tags=["灯光试灯交接"])


class TrialActionPayload(BaseModel):
    at: str | None = None


class TrialReturnPayload(BaseModel):
    measured_kelvin: str
    at: str | None = None


def _service():
    service = service_for("lighting_trial")
    if service is None:
        raise HTTPException(status_code=404, detail="试灯交接服务未注册")
    return service


@trial_router.get("/board")
def handover_board(booth_no: str | None = Query(default=None)) -> dict[str, Any]:
    """试灯交接视图：按展位+通道列出两班回执、占用与可领用时刻。"""
    return _service().handover_board(booth_no)


@trial_router.get("/board/{booth_no}")
def handover_board_for_booth(booth_no: str) -> dict[str, Any]:
    return _service().handover_board(booth_no)


@trial_router.post("/{entry_id}/acquire")
def acquire_channel(entry_id: int, payload: TrialActionPayload | None = None) -> dict[str, Any]:
    service = _service()
    at = payload.at if payload else None
    entry, message = service.acquire(entry_id, at)
    return {"ok": entry is not None, "message": message, "entry": entry}


@trial_router.post("/{entry_id}/start")
def start_trial(entry_id: int, payload: TrialActionPayload | None = None) -> dict[str, Any]:
    service = _service()
    at = payload.at if payload else None
    entry, message = service.start(entry_id, at)
    return {"ok": entry is not None, "message": message, "entry": entry}


@trial_router.post("/{entry_id}/return")
def return_trial(entry_id: int, payload: TrialReturnPayload) -> dict[str, Any]:
    service = _service()
    entry, message = service.return_trial(entry_id, payload.measured_kelvin, payload.at)
    return {"ok": entry is not None, "message": message, "entry": entry}


@trial_router.post("/{entry_id}/withdraw")
def withdraw_trial(entry_id: int) -> dict[str, Any]:
    entry, message = _service().withdraw(entry_id)
    return {"ok": entry is not None, "message": message, "entry": entry}
