from __future__ import annotations

import hmac
import re

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from .instabox_home import HomeVM


class StreamRequest(BaseModel):
    view_only: bool = Field(default=True, alias="viewOnly")


class DesktopRequest(BaseModel):
    action: str
    x: int | None = None
    y: int | None = None
    text: str | None = None
    key: str | None = None
    url: str | None = None


def owner_auth(vm: HomeVM):
    async def authorize(request: Request, x_vm_owner_key: str = Header(default="")):
        vm.require_configured()
        if not hmac.compare_digest(x_vm_owner_key.encode(), vm.owner_secret.encode()):
            raise HTTPException(401, "A valid VM owner key is required.")
    return authorize


def create_router(vm: HomeVM) -> APIRouter:
    guard = owner_auth(vm)
    router = APIRouter(prefix="/api/vm", dependencies=[Depends(guard)])

    @router.get("/status")
    async def status():
        return await vm.status()

    @router.post("/start")
    async def start():
        return await vm.start()

    @router.post("/stop")
    async def stop():
        return await vm.stop()

    @router.post("/stream")
    async def stream(payload: StreamRequest):
        return await vm.stream(payload.view_only)

    @router.get("/screenshot")
    async def screenshot():
        result = await vm.desktop_action("screenshot")
        import base64
        return Response(base64.b64decode(result["data"]), media_type=result["mime_type"],
                        headers={"Cache-Control": "no-store"})

    @router.post("/desktop")
    async def desktop(payload: DesktopRequest):
        return await vm.desktop_action(payload.action, x=payload.x, y=payload.y,
                                       text=payload.text, key=payload.key, url=payload.url)

    @router.get("/download")
    async def download(path: str = Query(min_length=1, max_length=1024)):
        content, media_type, filename = await vm.download(path)
        filename = re.sub(r"[^A-Za-z0-9._-]", "_", filename)[:120] or "workspace"
        return Response(content, media_type=media_type,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"',
                                 "Cache-Control": "no-store"})

    return router
