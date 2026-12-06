from __future__ import annotations

import asyncio
import json
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from cloudlearn.config import Settings
from cloudlearn.runner.app import create_runner_app
from cloudlearn.runner.lsp import LspBridge, server_configs
from cloudlearn.runner.workspace import WorkspaceError, Workspaces


@pytest.fixture
def runner(tmp_path: Path, course_root: Path) -> TestClient:
    settings = Settings(
        courses_dirs=str(course_root),
        data_dir=tmp_path / "data",
        workspaces_dir=tmp_path / "ws",
    )
    with TestClient(create_runner_app(settings)) as client:
        yield client


def starter(course_root: Path) -> str:
    return str(course_root / "test" / "labs" / "01-hello" / "starter")


def test_workspace_paths_are_contained(tmp_path: Path, course_root: Path):
    ws = Workspaces(tmp_path / "ws", [course_root])
    ws.init("test", "hello", starter(course_root))
    with pytest.raises(WorkspaceError):
        ws.resolve("test", "hello", "../../escape.txt")
    with pytest.raises(WorkspaceError):
        ws.path("../x", "hello")
    with pytest.raises(WorkspaceError):
        ws.init("test", "other", "/etc")  # starter must live in a course folder


def test_file_lifecycle(runner: TestClient, course_root: Path):
    r = runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    assert r.status_code == 200 and r.json()["created"] is True
    tree = runner.get("/workspaces/test/hello/tree").json()["entries"]
    assert [e["path"] for e in tree] == ["main.tf"]
    assert runner.put("/workspaces/test/hello/file", params={"path": "mod/x.tf"}, json={"content": "a"}).status_code == 200
    assert runner.get("/workspaces/test/hello/file", params={"path": "mod/x.tf"}).json()["content"] == "a"
    assert runner.post("/workspaces/test/hello/rename", json={"source": "mod/x.tf", "destination": "y.tf"}).status_code == 200
    assert runner.delete("/workspaces/test/hello/file", params={"path": "y.tf"}).status_code == 200
    assert runner.get("/workspaces/test/hello/file", params={"path": "../../etc/passwd"}).status_code == 400
    # Re-init without force keeps learner changes; force restores the starter.
    runner.put("/workspaces/test/hello/file", params={"path": "main.tf"}, json={"content": "changed"})
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    assert runner.get("/workspaces/test/hello/file", params={"path": "main.tf"}).json()["content"] == "changed"
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root), "force": True})
    assert runner.get("/workspaces/test/hello/file", params={"path": "main.tf"}).json()["content"] == "# todo\n"


def test_exec_and_timeout(runner: TestClient, course_root: Path):
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    r = runner.post("/workspaces/test/hello/exec", json={"command": "ls; echo $LAB_DIR; exit 3", "env": {"LAB_DIR": "/x"}})
    body = r.json()
    assert body["exit_code"] == 3 and "main.tf" in body["output"] and "/x" in body["output"]
    r = runner.post("/workspaces/test/hello/exec", json={"command": "sleep 5", "timeout": 0.5}).json()
    assert r["timed_out"] is True and r["exit_code"] is None


def test_terminal_session(runner: TestClient, course_root: Path):
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    with runner.websocket_connect("/workspaces/test/hello/terminal") as ws:
        ws.send_text(json.dumps({"t": "r", "rows": 30, "cols": 100}))
        ws.send_text(json.dumps({"t": "i", "d": "echo hello-$((40+2))\n"}))
        output = b""
        deadline = time.time() + 10
        while b"hello-42" not in output and time.time() < deadline:
            output += ws.receive_bytes()
        assert b"hello-42" in output


def test_registrations_are_scoped_to_languages():
    config = server_configs()["terraform"]
    bridge = LspBridge(None, config, Path("/tmp"), {})  # type: ignore[arg-type]
    caps = {"completionProvider": {"triggerCharacters": ["."]}, "hoverProvider": True, "textDocumentSync": 2}
    regs = bridge.build_registrations(caps)
    assert caps == {"textDocumentSync": 2}
    methods = {r["method"]: r["registerOptions"] for r in regs}
    assert methods["textDocument/completion"]["triggerCharacters"] == ["."]
    assert methods["textDocument/hover"]["documentSelector"] == [{"language": "terraform"}, {"language": "terraform-vars"}]


def test_real_uri_restores_case(tmp_path: Path):
    (tmp_path / "Modules").mkdir()
    (tmp_path / "Modules" / "Main.tf").write_text("")
    bridge = LspBridge(None, server_configs()["terraform"], tmp_path, {})  # type: ignore[arg-type]
    lowered = (tmp_path / "Modules" / "Main.tf").as_uri().lower()
    if str(tmp_path) == str(tmp_path).lower():
        assert bridge.real_uri(lowered) == (tmp_path / "Modules" / "Main.tf").as_uri()


@pytest.mark.skipif(shutil.which("terraform-ls") is None, reason="terraform-ls not installed")
def test_terraform_language_server_through_bridge(runner: TestClient, course_root: Path):
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    root = Path(runner.get("/workspaces/test/hello/tree").json()["root"])
    tf_uri = (root / "main.tf").as_uri()
    text = 'resource "aws_s3_bucket" "b" {\n  \n}\n'
    with runner.websocket_connect("/workspaces/test/hello/lsp/terraform") as ws:

        def request(rid, method, params):
            ws.send_text(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}))
            while True:
                message = json.loads(ws.receive_text())
                if message.get("id") == rid and "method" not in message:
                    return message
                if message.get("method") == "client/registerCapability":
                    registered.extend(r["method"] for r in message["params"]["registrations"])
                    ws.send_text(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": None}))
                elif "id" in message and "method" in message:
                    ws.send_text(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": None}))

        registered: list[str] = []
        init = request(1, "initialize", {"processId": None, "rootUri": None, "capabilities": {}})
        assert "completionProvider" not in init["result"]["capabilities"]
        ws.send_text(json.dumps({"jsonrpc": "2.0", "method": "initialized", "params": {}}))
        for uri, language, body in ((tf_uri, "terraform", text), ((root / "x.py").as_uri(), "python", "import os\n")):
            ws.send_text(json.dumps({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
                "textDocument": {"uri": uri, "languageId": language, "version": 1, "text": body}}}))
        result = request(2, "textDocument/completion", {"textDocument": {"uri": tf_uri}, "position": {"line": 1, "character": 2}})
        labels = [i["label"] for i in (result["result"] or {}).get("items", [])]
        assert "bucket" in labels
        assert "textDocument/completion" in registered
        # The Python document was never forwarded, so requests for it get an empty answer.
        other = request(3, "textDocument/hover", {"textDocument": {"uri": (root / "x.py").as_uri()}, "position": {"line": 0, "character": 1}})
        assert other["result"] is None


def test_errors_for_read_only_requests_become_empty_results():
    bridge = LspBridge(None, server_configs()["terraform"], Path("/tmp"), {})  # type: ignore[arg-type]
    bridge.pending = {7: "textDocument/hover", 8: "workspace/executeCommand"}
    error = {"code": -32098, "message": "position outside of any attribute name, value or block"}
    assert bridge.soften({"jsonrpc": "2.0", "id": 7, "error": error}) == {"jsonrpc": "2.0", "id": 7, "result": None}
    # Other requests keep their errors, and every response clears its pending entry.
    assert bridge.soften({"jsonrpc": "2.0", "id": 8, "error": error})["error"] == error
    assert bridge.pending == {}


class Recorder(LspBridge):
    """A bridge without a socket or process: it records what it would send."""

    def __init__(self, name: str, root: Path = Path("/tmp")):
        super().__init__(None, server_configs()[name], root, {})  # type: ignore[arg-type]
        self.sent_server: list[dict] = []
        self.sent_client: list[dict] = []

    async def to_server(self, message):
        self.sent_server.append(message)

    async def to_client(self, message):
        self.sent_client.append(message)


def test_unhandled_server_requests_are_answered_by_the_bridge(tmp_path: Path):
    bridge = Recorder("python", tmp_path)

    async def scenario():
        # Monaco's client would answer these with an error, which makes basedpyright exit.
        await bridge.on_server({"jsonrpc": "2.0", "id": 3, "method": "workspace/diagnostic/refresh"})
        await bridge.on_server({"jsonrpc": "2.0", "id": 4, "method": "workspace/workspaceFolders"})
        await bridge.on_server({"jsonrpc": "2.0", "id": 5, "method": "workspace/configuration",
                                "params": {"items": [{"section": "basedpyright.analysis"}]}})
        # The client does handle this one.
        await bridge.on_server({"jsonrpc": "2.0", "id": 6, "method": "workspace/inlayHint/refresh"})

    asyncio.run(scenario())
    replies = {m["id"]: m["result"] for m in bridge.sent_server}
    assert replies[3] is None
    assert replies[4] == [{"uri": tmp_path.as_uri(), "name": tmp_path.name}]
    assert replies[5][0]["typeCheckingMode"] == "basic"
    assert [m["id"] for m in bridge.sent_client] == [6]


def test_server_registrations_are_scoped_and_filtered():
    bridge = Recorder("python")

    async def scenario():
        await bridge.on_server({"jsonrpc": "2.0", "id": 2, "method": "client/registerCapability", "params": {"registrations": [
            {"id": "a", "method": "textDocument/diagnostic", "registerOptions": {"documentSelector": None}},
            {"id": "b", "method": "workspace/didChangeWatchedFiles", "registerOptions": {"watchers": []}},
            {"id": "c", "method": "textDocument/semanticTokens", "registerOptions": {"legend": {}}},
        ]}})
        await bridge.on_server({"jsonrpc": "2.0", "id": 3, "method": "client/unregisterCapability", "params": {"unregisterations": [
            {"id": "a", "method": "textDocument/diagnostic"}, {"id": "b", "method": "workspace/didChangeWatchedFiles"},
        ]}})

    asyncio.run(scenario())
    # The server gets its answers straight away...
    assert [m["id"] for m in bridge.sent_server] == [2, 3]
    # ...and the client only sees registrations it can handle, one per request.
    sent = [(m["method"], m["params"]) for m in bridge.sent_client]
    registered = [p["registrations"][0] for method, p in sent if method == "client/registerCapability"]
    assert [r["method"] for r in registered] == ["textDocument/diagnostic", "textDocument/semanticTokens/full"]
    assert registered[0]["registerOptions"]["documentSelector"] == [{"language": "python"}]
    unregistered = [p["unregisterations"][0]["id"] for method, p in sent if method == "client/unregisterCapability"]
    assert unregistered == ["a"]
    assert all(str(m["id"]).startswith("cloudlearn:") for m in bridge.sent_client)


@pytest.mark.skipif(shutil.which("basedpyright-langserver") is None, reason="basedpyright not installed")
def test_python_language_server_through_bridge(runner: TestClient, course_root: Path):
    runner.post("/workspaces/test/hello/init", json={"starter": starter(course_root)})
    root = Path(runner.get("/workspaces/test/hello/tree").json()["root"])
    uri = (root / "explore.py").as_uri()
    with runner.websocket_connect("/workspaces/test/hello/lsp/python") as ws:

        def request(rid, method, params):
            ws.send_text(json.dumps({"jsonrpc": "2.0", "id": rid, "method": method, "params": params}))
            while True:
                message = json.loads(ws.receive_text())
                if message.get("id") == rid and "method" not in message:
                    return message
                if "id" in message and "method" in message:
                    # Only requests that Monaco's client can answer may reach it.
                    assert message["method"] in ("client/registerCapability", "workspace/inlayHint/refresh"), message
                    ws.send_text(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": None}))

        request(1, "initialize", {"processId": None, "rootUri": None, "capabilities": {
            "textDocument": {"diagnostic": {"dynamicRegistration": True}}}})
        ws.send_text(json.dumps({"jsonrpc": "2.0", "method": "initialized", "params": {}}))
        ws.send_text(json.dumps({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": uri, "languageId": "python", "version": 1, "text": "import os\nos."}}}))
        time.sleep(1.5)  # long enough for the server's refresh requests that used to make it exit
        result = request(2, "textDocument/completion", {"textDocument": {"uri": uri}, "position": {"line": 1, "character": 3}})
        items = result["result"]["items"] if isinstance(result["result"], dict) else result["result"]
        assert "path" in [i["label"] for i in items]


def test_runner_creates_the_shared_token_file(tmp_path: Path, course_root: Path):
    token_file = tmp_path / "secret" / "runner-token"
    settings = Settings(courses_dirs=str(course_root), data_dir=tmp_path / "d", workspaces_dir=tmp_path / "w",
                        runner_token_file=str(token_file))
    assert settings.resolve_runner_token() == ""  # the app, before the runner has started
    with TestClient(create_runner_app(settings)) as client:
        token = token_file.read_text()
        assert len(token) > 30 and oct(token_file.stat().st_mode & 0o777) == "0o600"
        assert client.get("/info").status_code == 401
        assert client.get("/info", headers={"x-runner-token": token}).status_code == 200
    # The app now finds it, and a restarted runner keeps the same secret.
    assert settings.resolve_runner_token() == token
    create_runner_app(settings)
    assert token_file.read_text() == token
