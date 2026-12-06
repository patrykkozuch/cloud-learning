"""Talking to the lab runner: JSON calls over HTTP and WebSocket pass-through for terminals and LSP."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Callable
from typing import Any

import httpx
from starlette.websockets import WebSocket, WebSocketDisconnect, WebSocketState
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed, InvalidStatus

log = logging.getLogger("cloudlearn.web")


class RunnerError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class RunnerClient:
    def __init__(self, base_url: str, token: str | Callable[[], str] = ""):
        self.base_url = base_url.rstrip("/")
        # The token can come from a function: with a token file it may appear only after the
        # runner has started, and it changes if the runner's secret volume is recreated.
        self._token_source = token if callable(token) else (lambda: token)
        self._token = ""
        self._client: httpx.AsyncClient | None = None
        self._info: dict[str, Any] | None = None

    @property
    def headers(self) -> dict[str, str]:
        if not self._token:
            self._token = self._token_source()
        return {"x-runner-token": self._token} if self._token else {}

    @property
    def client(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(base_url=self.base_url, timeout=30)
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def call(self, method: str, path: str, *, timeout: float | None = None, **kwargs: Any) -> Any:
        """Call the runner and return its JSON body; raise RunnerError with the runner's message on failure."""
        try:
            response = await self.client.request(
                method, path, headers=self.headers, timeout=timeout if timeout is not None else 30, **kwargs
            )
        except httpx.HTTPError as exc:
            raise RunnerError(f"The lab runner is not reachable at {self.base_url} ({exc.__class__.__name__}).") from exc
        if response.status_code == 401:
            self._token = ""  # read it again next time
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail")
            except ValueError:
                detail = None
            raise RunnerError(str(detail or f"runner error {response.status_code}"), response.status_code)
        return response.json()

    async def info(self, refresh: bool = False) -> dict[str, Any] | None:
        """Tool versions and language servers, cached; None while the runner is down."""
        if self._info is None or refresh:
            try:
                self._info = await self.call("GET", "/info", timeout=40)
            except RunnerError:
                return None
        return self._info

    # ------------------------------------------------------------------ websockets

    def ws_url(self, path: str) -> str:
        return ("wss://" if self.base_url.startswith("https") else "ws://") + self.base_url.split("://", 1)[1] + path

    async def proxy_websocket(self, client: WebSocket, path: str) -> None:
        """Relay a browser WebSocket to the runner until either side closes."""
        try:
            upstream = await connect(
                self.ws_url(path),
                additional_headers=self.headers,
                max_size=None,
                open_timeout=15,
                ping_interval=20,
                ping_timeout=60,
            )
        except InvalidStatus:
            await client.close(code=4404)
            return
        except (OSError, TimeoutError) as exc:
            log.warning("runner websocket %s unavailable: %s", path, exc)
            await client.close(code=1011)
            return
        await client.accept()

        async def browser_to_runner() -> None:
            with contextlib.suppress(WebSocketDisconnect, ConnectionClosed):
                while True:
                    message = await client.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    if message.get("bytes") is not None:
                        await upstream.send(message["bytes"])
                    elif message.get("text") is not None:
                        await upstream.send(message["text"])

        async def runner_to_browser() -> None:
            with contextlib.suppress(ConnectionClosed, WebSocketDisconnect, RuntimeError):
                async for message in upstream:
                    if isinstance(message, bytes):
                        await client.send_bytes(message)
                    else:
                        await client.send_text(message)

        tasks = [asyncio.create_task(browser_to_runner()), asyncio.create_task(runner_to_browser())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await upstream.close()
            if client.application_state != WebSocketState.DISCONNECTED:
                with contextlib.suppress(Exception):
                    await client.close(code=upstream.close_code or 1000)
