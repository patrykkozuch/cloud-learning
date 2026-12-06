"""HTTP/WebSocket API of the lab runner (internal; the app proxies browser traffic to it)."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import shutil
import subprocess
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.websockets import WebSocketDisconnect

from cloudlearn import __version__
from cloudlearn.config import Settings, get_settings
from cloudlearn.runner.lsp import LspBridge, server_configs
from cloudlearn.runner.processes import (
    TerminalManager,
    base_env,
    cloud_env,
    control_message,
    prepare_environment,
    run_command,
)
from cloudlearn.runner.workspace import WorkspaceError, Workspaces

log = logging.getLogger("cloudlearn.runner")


class InitRequest(BaseModel):
    starter: str | None = None
    force: bool = False


class FileWrite(BaseModel):
    content: str


class RenameRequest(BaseModel):
    source: str
    destination: str


class PathRequest(BaseModel):
    path: str


class ExecRequest(BaseModel):
    command: str
    timeout: float = Field(180, gt=0, le=3600)
    env: dict[str, str] = {}


def _tool_version(command: list[str]) -> str | None:
    if not shutil.which(command[0]):
        return None
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=15)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = (result.stdout or result.stderr).strip().splitlines()
    return lines[0] if lines else None


def create_runner_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    workspaces = Workspaces(settings.workspaces_dir, settings.course_roots)
    terminals = TerminalManager()
    servers = server_configs()
    aws_env = cloud_env(settings.cloud_endpoint)
    token = settings.resolve_runner_token(create=True)

    def lab_env(extra: dict[str, str]) -> dict[str, str]:
        return base_env({**aws_env, **extra})

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        prepare_environment()

        async def reaper() -> None:
            while True:
                await asyncio.sleep(60)
                terminals.reap_idle()

        task = asyncio.create_task(reaper())
        yield
        task.cancel()
        terminals.close_all()

    app = FastAPI(title="CloudLearn runner", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)

    def from_browser(headers: Any) -> bool:
        # Only the web app talks to the runner, and it never sends these. Browsers mark every
        # request with Origin and/or Sec-Fetch-Site, so refusing them stops other web pages from
        # driving the runner (cross-site requests, DNS rebinding, WebSocket hijacking).
        return bool(headers.get("origin") or headers.get("sec-fetch-site"))

    @app.middleware("http")
    async def refuse_browsers(request: Request, call_next: Any) -> Any:
        if from_browser(request.headers):
            return JSONResponse({"detail": "the runner only accepts requests from the CloudLearn app"}, status_code=403)
        return await call_next(request)

    def authorise(request: Request) -> None:
        if token and not hmac.compare_digest(request.headers.get("x-runner-token", ""), token):
            raise HTTPException(401, "invalid runner token")

    async def authorise_ws(websocket: WebSocket) -> bool:
        if from_browser(websocket.headers):
            await websocket.close(code=4403)
            return False
        if token and not hmac.compare_digest(websocket.headers.get("x-runner-token", ""), token):
            await websocket.close(code=4401)
            return False
        return True

    @app.exception_handler(WorkspaceError)
    async def workspace_error(_request: Request, exc: WorkspaceError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        return {"ok": True}

    @app.get("/info", dependencies=[Depends(authorise)])
    async def info() -> dict[str, Any]:
        loop = asyncio.get_running_loop()
        tools = {
            "terraform": ["terraform", "version"],
            "aws": ["aws", "--version"],
            "python": ["python3", "--version"],
        }
        versions = {}
        for name, command in tools.items():
            versions[name] = await loop.run_in_executor(None, _tool_version, command)
        return {
            "tools": versions,
            "lsp": [{"name": s.name, "label": s.label, "languages": s.languages} for s in servers.values() if s.available],
            "aws_endpoint": lab_env({}).get("AWS_ENDPOINT_URL"),
        }

    prefix = "/workspaces/{course}/{lab}"

    @app.post(prefix + "/init", dependencies=[Depends(authorise)])
    async def init(course: str, lab: str, body: InitRequest) -> dict[str, Any]:
        if body.force:
            terminals.close(f"{course}/{lab}")
        return workspaces.init(course, lab, body.starter, force=body.force)

    @app.get(prefix + "/tree", dependencies=[Depends(authorise)])
    async def tree(course: str, lab: str) -> dict[str, Any]:
        return {"root": str(workspaces.path(course, lab)), "entries": workspaces.tree(course, lab)}

    @app.get(prefix + "/file", dependencies=[Depends(authorise)])
    async def read_file(course: str, lab: str, path: str) -> dict[str, Any]:
        content, mtime = workspaces.read(course, lab, path)
        return {"path": path, "content": content, "mtime": mtime}

    @app.put(prefix + "/file", dependencies=[Depends(authorise)])
    async def write_file(course: str, lab: str, path: str, body: FileWrite) -> dict[str, Any]:
        return {"ok": True, "mtime": workspaces.write(course, lab, path, body.content)}

    @app.delete(prefix + "/file", dependencies=[Depends(authorise)])
    async def delete_file(course: str, lab: str, path: str) -> dict[str, Any]:
        workspaces.delete(course, lab, path)
        return {"ok": True}

    @app.post(prefix + "/mkdir", dependencies=[Depends(authorise)])
    async def mkdir(course: str, lab: str, body: PathRequest) -> dict[str, Any]:
        workspaces.mkdir(course, lab, body.path)
        return {"ok": True}

    @app.post(prefix + "/rename", dependencies=[Depends(authorise)])
    async def rename(course: str, lab: str, body: RenameRequest) -> dict[str, Any]:
        workspaces.rename(course, lab, body.source, body.destination)
        return {"ok": True}

    @app.post(prefix + "/exec", dependencies=[Depends(authorise)])
    async def execute(course: str, lab: str, body: ExecRequest) -> dict[str, Any]:
        root = workspaces.path(course, lab)
        if not root.exists():
            raise WorkspaceError("workspace not initialised", 404)
        env = lab_env({"WORKSPACE": str(root), "NO_COLOR": "1", **body.env})
        return await run_command(body.command, root, env, body.timeout)

    @app.websocket(prefix + "/terminal")
    async def terminal(websocket: WebSocket, course: str, lab: str) -> None:
        if not await authorise_ws(websocket):
            return
        try:
            root = workspaces.path(course, lab)
        except WorkspaceError:
            await websocket.close(code=4400)
            return
        await websocket.accept()
        root.mkdir(parents=True, exist_ok=True)
        key = f"{course}/{lab}"
        session = terminals.get(key, root, lab_env({"WORKSPACE": str(root)}))
        queue = session.attach()

        async def pump() -> None:
            while True:
                data = await queue.get()
                if data is None:
                    await websocket.send_text('{"t":"exit"}')
                    return
                await websocket.send_bytes(data)

        sender = asyncio.create_task(pump())
        try:
            while True:
                message = await websocket.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes"):
                    session.write(message["bytes"])
                    continue
                control = control_message(message.get("text") or "")
                if not control:
                    continue
                kind = control.get("t")
                if kind == "i":
                    session.write(str(control.get("d", "")).encode())
                elif kind == "r":
                    session.resize(int(control.get("rows", 24)), int(control.get("cols", 80)))
                elif kind == "restart":
                    session.detach(queue)
                    terminals.close(key)
                    session = terminals.get(key, root, lab_env({"WORKSPACE": str(root)}))
                    queue = session.attach()
                    sender.cancel()
                    sender = asyncio.create_task(pump())
        except WebSocketDisconnect:
            pass
        finally:
            session.detach(queue)
            sender.cancel()
            with contextlib.suppress(Exception):
                await websocket.close()

    @app.websocket(prefix + "/lsp/{server}")
    async def lsp(websocket: WebSocket, course: str, lab: str, server: str) -> None:
        if not await authorise_ws(websocket):
            return
        config = servers.get(server)
        try:
            root = workspaces.path(course, lab)
        except WorkspaceError:
            root = None
        if config is None or not config.available or root is None or not root.exists():
            await websocket.close(code=4404)
            return
        await websocket.accept()
        bridge = LspBridge(websocket, config, root, lab_env({"WORKSPACE": str(root)}))
        try:
            await bridge.run()
        finally:
            with contextlib.suppress(Exception):
                await websocket.close()

    return app
