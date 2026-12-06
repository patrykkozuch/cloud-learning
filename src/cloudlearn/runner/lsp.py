"""Bridge between the browser's Monaco LSP client (WebSocket) and a language server (stdio).

Monaco's built-in client (``monaco.lsp.MonacoLspClient``) is generic: it initialises
without a workspace folder, syncs *every* open editor model to the server and registers
providers for all languages. With several servers on one page (Terraform + Python) that
would mix things up, so this bridge:

1. injects the workspace folder, initialisation options and ``workspace/configuration``
   support into ``initialize``;
2. turns the server's static capabilities into dynamic registrations scoped to the
   server's languages, so each server only serves its own files, and scopes the server's
   own dynamic registrations the same way;
3. forwards document sync only for documents in the server's languages;
4. answers requests for documents it does not own with ``null``;
5. answers the server requests Monaco's client has no handler for (``workspace/configuration``
   from the server's settings, refresh requests, ...): the client would reply with an error,
   and some servers exit on that;
6. maps the client's lower-cased URIs back to the real file names on disk;
7. turns error responses to read-only requests (hover, completion, ...) into empty results.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import shutil
import sys
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from starlette.websockets import WebSocket, WebSocketDisconnect

log = logging.getLogger("cloudlearn.lsp")

STATIC_TO_DYNAMIC = {
    "completionProvider": "textDocument/completion",
    "hoverProvider": "textDocument/hover",
    "signatureHelpProvider": "textDocument/signatureHelp",
    "declarationProvider": "textDocument/declaration",
    "definitionProvider": "textDocument/definition",
    "typeDefinitionProvider": "textDocument/typeDefinition",
    "implementationProvider": "textDocument/implementation",
    "referencesProvider": "textDocument/references",
    "documentHighlightProvider": "textDocument/documentHighlight",
    "documentSymbolProvider": "textDocument/documentSymbol",
    "codeActionProvider": "textDocument/codeAction",
    "codeLensProvider": "textDocument/codeLens",
    "documentLinkProvider": "textDocument/documentLink",
    "colorProvider": "textDocument/documentColor",
    "documentFormattingProvider": "textDocument/formatting",
    "documentRangeFormattingProvider": "textDocument/rangeFormatting",
    "documentOnTypeFormattingProvider": "textDocument/onTypeFormatting",
    "renameProvider": "textDocument/rename",
    "foldingRangeProvider": "textDocument/foldingRange",
    "selectionRangeProvider": "textDocument/selectionRange",
    # Monaco's client files semantic tokens under the ".../full" request, not the spec's name.
    "semanticTokensProvider": "textDocument/semanticTokens/full",
    "inlayHintProvider": "textDocument/inlayHint",
    "diagnosticProvider": "textDocument/diagnostic",
}
# Registrations Monaco's client has a feature for. It rejects a registration request that
# names a method it does not know, so the bridge passes on only these.
CLIENT_REGISTRATIONS = {
    "textDocument/codeAction",
    "textDocument/codeLens",
    "textDocument/completion",
    "textDocument/declaration",
    "textDocument/definition",
    "textDocument/diagnostic",
    "textDocument/didChange",
    "textDocument/documentHighlight",
    "textDocument/documentLink",
    "textDocument/documentSymbol",
    "textDocument/foldingRange",
    "textDocument/formatting",
    "textDocument/hover",
    "textDocument/implementation",
    "textDocument/inlayHint",
    "textDocument/onTypeFormatting",
    "textDocument/rangeFormatting",
    "textDocument/references",
    "textDocument/rename",
    "textDocument/selectionRange",
    "textDocument/semanticTokens/full",
    "textDocument/signatureHelp",
    "textDocument/typeDefinition",
    "workspace/executeCommand",
}
# Server-to-client requests Monaco's client answers itself. The bridge answers all others.
CLIENT_REQUESTS = {"workspace/inlayHint/refresh"}
SYNC_METHODS = {"textDocument/didChange", "textDocument/didClose", "textDocument/didSave", "textDocument/willSave"}
# Requests where a server error only means "nothing to show here" (e.g. hovering a comment).
# Monaco's client turns error responses into uncaught exceptions, so the bridge answers them
# with an empty result instead.
SOFT_FAIL_METHODS = {
    "textDocument/hover",
    "textDocument/completion",
    "completionItem/resolve",
    "textDocument/signatureHelp",
    "textDocument/declaration",
    "textDocument/definition",
    "textDocument/typeDefinition",
    "textDocument/implementation",
    "textDocument/references",
    "textDocument/documentHighlight",
    "textDocument/documentSymbol",
    "textDocument/codeAction",
    "textDocument/codeLens",
    "codeLens/resolve",
    "textDocument/documentLink",
    "documentLink/resolve",
    "textDocument/foldingRange",
    "textDocument/selectionRange",
    "textDocument/semanticTokens/full",
    "textDocument/semanticTokens/full/delta",
    "textDocument/semanticTokens/range",
    "textDocument/inlayHint",
    "inlayHint/resolve",
    "textDocument/prepareRename",
}


@dataclass
class ServerConfig:
    name: str
    label: str
    command: list[str]
    languages: list[str]
    settings: dict[str, Any] = field(default_factory=dict)
    init_options: dict[str, Any] | None = None

    @property
    def available(self) -> bool:
        return shutil.which(self.command[0]) is not None

    def section(self, name: str | None) -> Any:
        value: Any = self.settings
        if not name:
            return value
        for part in name.split("."):
            if not isinstance(value, dict) or part not in value:
                return None
            value = value[part]
        return value


def server_configs() -> dict[str, ServerConfig]:
    """Language servers the runner knows how to start. Missing binaries are skipped."""
    python = sys.executable
    configs = [
        ServerConfig(
            name="terraform",
            label="terraform-ls",
            command=["terraform-ls", "serve"],
            languages=["terraform", "terraform-vars"],
            init_options={"experimentalFeatures": {"prefillRequiredFields": True}},
        ),
        ServerConfig(
            name="python",
            label="basedpyright",
            command=["basedpyright-langserver", "--stdio"],
            languages=["python"],
            settings={
                "python": {"pythonPath": python},
                "basedpyright": {
                    "analysis": {
                        "typeCheckingMode": "basic",
                        "diagnosticMode": "openFilesOnly",
                        "autoImportCompletions": True,
                        "inlayHints": {"variableTypes": False, "callArgumentNames": False},
                    }
                },
            },
        ),
    ]
    return {c.name: c for c in configs}


def _uri_to_path(uri: str) -> Path:
    return Path(unquote(urlparse(uri).path))


class LspBridge:
    def __init__(self, websocket: WebSocket, config: ServerConfig, root: Path, env: dict[str, str]):
        self.ws = websocket
        self.config = config
        self.root = root
        self.env = env
        self.open_docs: dict[str, str] = {}  # lower-cased URI -> real URI
        self.init_id: Any = None
        self.registrations: list[dict[str, Any]] = []
        self.pending: dict[Any, str] = {}  # id -> method of client requests sent to the server
        self.forwarded: set[Any] = set()  # ids of the server's registrations passed to the client
        self.selector = [{"language": language} for language in config.languages]
        self.requests = 0
        self.stderr_tail: deque[str] = deque(maxlen=20)
        self.proc: asyncio.subprocess.Process | None = None

    # ------------------------------------------------------------------ plumbing

    async def run(self) -> None:
        self.proc = await asyncio.create_subprocess_exec(
            *self.config.command,
            cwd=str(self.root),
            env=self.env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        server = asyncio.create_task(self._pump_server())
        tasks = [asyncio.create_task(self._pump_client()), server, asyncio.create_task(self._drain_stderr())]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                error = task.exception()
                if error is not None and not isinstance(error, WebSocketDisconnect):
                    log.warning("[%s] bridge error: %r", self.config.name, error, exc_info=error)
            if server in done:
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(self.proc.wait(), 2)
                output = "\n".join(self.stderr_tail)
                log.warning(
                    "%s stopped (exit code %s)%s",
                    self.config.label,
                    self.proc.returncode,
                    f"; last output:\n{output}" if output else "",
                )
        finally:
            for task in tasks:
                task.cancel()
            await self._stop()

    async def _stop(self) -> None:
        if self.proc and self.proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self.proc.terminate()
            try:
                await asyncio.wait_for(self.proc.wait(), 3)
            except TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self.proc.kill()

    async def to_server(self, message: dict[str, Any]) -> None:
        assert self.proc and self.proc.stdin
        body = json.dumps(message, separators=(",", ":")).encode()
        self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        await self.proc.stdin.drain()

    async def to_client(self, message: dict[str, Any]) -> None:
        await self.ws.send_text(json.dumps(message, separators=(",", ":")))

    async def request_client(self, method: str, params: dict[str, Any]) -> None:
        """Send the client a request of the bridge's own. Its reply is dropped (see on_client)."""
        self.requests += 1
        await self.to_client({"jsonrpc": "2.0", "id": f"cloudlearn:{self.requests}", "method": method, "params": params})

    async def reply(self, request: dict[str, Any], result: Any) -> None:
        await self.to_server({"jsonrpc": "2.0", "id": request["id"], "result": result})

    async def _pump_client(self) -> None:
        with contextlib.suppress(WebSocketDisconnect):
            while True:
                raw = await self.ws.receive_text()
                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if isinstance(message, dict):
                    await self.on_client(message)

    async def _pump_server(self) -> None:
        assert self.proc and self.proc.stdout
        reader = self.proc.stdout
        while True:
            length = None
            while True:
                line = await reader.readline()
                if not line:
                    return
                line = line.strip()
                if not line:
                    break
                name, _, value = line.decode("ascii", errors="replace").partition(":")
                if name.lower() == "content-length":
                    length = int(value.strip())
            if length is None:
                continue
            body = await reader.readexactly(length)
            try:
                message = json.loads(body)
            except json.JSONDecodeError:
                continue
            await self.on_server(message)

    async def _drain_stderr(self) -> None:
        assert self.proc and self.proc.stderr
        while line := await self.proc.stderr.readline():
            text = line.decode(errors="replace").rstrip()
            self.stderr_tail.append(text)
            log.debug("[%s] %s", self.config.name, text)
        await asyncio.Event().wait()  # keep running until cancelled

    # ------------------------------------------------------------------ rewriting

    def real_uri(self, uri: str) -> str:
        """Map a (possibly lower-cased) file URI to the file's real name on disk."""
        path = _uri_to_path(uri)
        if path.exists():
            return path.as_uri()
        root = str(self.root)
        text = str(path)
        if not text.lower().startswith(root.lower()):
            return uri
        current = self.root
        for part in Path(text[len(root) :].lstrip("/")).parts:
            if not current.is_dir():
                return uri
            match = next((c for c in current.iterdir() if c.name.lower() == part.lower()), None)
            if match is None:
                return uri
            current = match
        return current.as_uri()

    def build_registrations(self, capabilities: dict[str, Any]) -> list[dict[str, Any]]:
        registrations = []
        for key, method in STATIC_TO_DYNAMIC.items():
            value = capabilities.pop(key, None)
            if not value or method not in CLIENT_REGISTRATIONS:
                continue
            options = dict(value) if isinstance(value, dict) else {}
            options["documentSelector"] = self.selector
            registrations.append({"id": f"cloudlearn-{self.config.name}-{key}", "method": method, "registerOptions": options})
        return registrations

    def scope(self, selector: Any) -> list[dict[str, Any]]:
        """Restrict a document selector to the server's languages."""
        if isinstance(selector, list):
            mine = [f for f in selector if isinstance(f, dict) and f.get("language") in self.config.languages]
            if mine:
                return mine
        return self.selector

    def adapt_registration(self, registration: dict[str, Any]) -> dict[str, Any] | None:
        """Make one of the server's dynamic registrations fit Monaco's client, or drop it."""
        method = registration.get("method")
        if method == "textDocument/semanticTokens":
            method = "textDocument/semanticTokens/full"
        if method not in CLIENT_REGISTRATIONS:
            return None
        options = dict(registration.get("registerOptions") or {})
        if method.startswith("textDocument/"):
            options["documentSelector"] = self.scope(options.get("documentSelector"))
        self.forwarded.add(registration.get("id"))
        return {**registration, "method": method, "registerOptions": options}

    def answer(self, method: str, params: dict[str, Any]) -> Any:
        """The bridge's reply to a server request that Monaco's client has no handler for."""
        if method == "workspace/configuration":
            return [self.config.section(item.get("section")) for item in params.get("items", [])]
        if method == "workspace/workspaceFolders":
            return [{"uri": self.root.as_uri(), "name": self.root.name}]
        if method == "workspace/applyEdit":
            return {"applied": False, "failureReason": "The editor does not apply workspace edits."}
        if method == "window/showDocument":
            return {"success": False}
        return None  # refresh requests, progress tokens, message requests, ...

    async def on_client(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method is None:
            if str(message.get("id", "")).startswith("cloudlearn:"):
                return  # reply to a request the bridge itself sent
            await self.to_server(message)
            return
        params = message.get("params")
        if method == "initialize" and isinstance(params, dict):
            self.init_id = message.get("id")
            root_uri = self.root.as_uri()
            params["rootUri"] = root_uri
            params["rootPath"] = str(self.root)
            params["workspaceFolders"] = [{"uri": root_uri, "name": self.root.name}]
            if self.config.init_options is not None:
                params["initializationOptions"] = self.config.init_options
            workspace = params.setdefault("capabilities", {}).setdefault("workspace", {})
            workspace["configuration"] = True
            workspace["workspaceFolders"] = True
        elif method == "initialized":
            await self.to_server(message)
            # One request per registration: the client rejects a request as a whole if it fails.
            for registration in self.registrations:
                await self.request_client("client/registerCapability", {"registrations": [registration]})
            return
        elif method == "textDocument/didOpen" and isinstance(params, dict):
            document = params.get("textDocument", {})
            if document.get("languageId") not in self.config.languages:
                return
            real = self.real_uri(document["uri"])
            self.open_docs[document["uri"].lower()] = real
            document["uri"] = real
        elif isinstance(params, dict) and isinstance(params.get("textDocument"), dict) and "uri" in params["textDocument"]:
            key = params["textDocument"]["uri"].lower()
            if key not in self.open_docs:
                if method not in SYNC_METHODS and "id" in message:
                    await self.to_client({"jsonrpc": "2.0", "id": message["id"], "result": None})
                return
            params["textDocument"]["uri"] = self.open_docs[key]
            if method == "textDocument/didClose":
                del self.open_docs[key]
        if "id" in message:
            self.pending[message["id"]] = method
        await self.to_server(message)

    def soften(self, message: dict[str, Any]) -> dict[str, Any]:
        """Replace an error response to a read-only request with an empty result."""
        request = self.pending.pop(message.get("id"), None)
        if "error" in message and request in SOFT_FAIL_METHODS:
            log.debug("[%s] %s failed: %s", self.config.name, request, message["error"])
            return {"jsonrpc": "2.0", "id": message["id"], "result": None}
        return message

    async def on_server(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        if method is None and "id" in message:  # a response
            message = self.soften(message)
            if message.get("id") == self.init_id and isinstance(message.get("result"), dict):
                capabilities = message["result"].setdefault("capabilities", {})
                self.registrations = self.build_registrations(capabilities)
        elif method is not None and "id" in message and method not in CLIENT_REQUESTS:  # a request
            await self.on_server_request(method, message)
            return
        await self.to_client(message)

    async def on_server_request(self, method: str, message: dict[str, Any]) -> None:
        params = message.get("params") if isinstance(message.get("params"), dict) else {}
        if method == "client/registerCapability":
            await self.reply(message, None)
            adapted = (self.adapt_registration(r) for r in params.get("registrations", []) if isinstance(r, dict))
            for registration in filter(None, adapted):
                await self.request_client(method, {"registrations": [registration]})
        elif method == "client/unregisterCapability":
            await self.reply(message, None)
            # (sic: the protocol spells it "unregisterations")
            for item in params.get("unregisterations", []):
                if isinstance(item, dict) and item.get("id") in self.forwarded:
                    self.forwarded.discard(item["id"])
                    await self.request_client(method, {"unregisterations": [item]})
        else:
            await self.reply(message, self.answer(method, params))
