"""Lab API: workspace files, checks, hints and solutions; WebSocket relays for the terminal and LSP."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote, urlparse

from fastapi import APIRouter, Request, WebSocket
from pydantic import BaseModel

from cloudlearn.content.markdown import render_markdown
from cloudlearn.content.models import Course, Lab
from cloudlearn.learning.gamification import LAB_XP, UNASSISTED_BONUS
from cloudlearn.learning.progress import lab_row
from cloudlearn.runner.workspace import HIDDEN_DIRS
from cloudlearn.web.app import AppState, get_state
from cloudlearn.web.routes.common import get_lab

router = APIRouter()

SOLUTION_MAX_BYTES = 200_000


def _ws(course: Course, lab: Lab) -> str:
    return f"/workspaces/{course.id}/{lab.id}"


class InitIn(BaseModel):
    force: bool = False


class ContentIn(BaseModel):
    content: str


class PathIn(BaseModel):
    path: str


class RenameIn(BaseModel):
    source: str
    destination: str


@router.post("/api/labs/{course_id}/{lab_id}/init")
async def init_workspace(request: Request, course_id: str, lab_id: str, body: InitIn) -> dict[str, Any]:
    """Create the lab workspace from the starter files (``force`` restores them, discarding your changes)."""
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    result = await state.runner.call("POST", _ws(course, lab) + "/init",
                                     json={"starter": str(lab.starter_dir), "force": body.force})
    tree = await state.runner.call("GET", _ws(course, lab) + "/tree")
    with state.db.session() as session:
        lab_row(state.context(session), course.id, lab.id)
    return {**result, **tree}


@router.get("/api/labs/{course_id}/{lab_id}/tree")
async def tree(request: Request, course_id: str, lab_id: str) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("GET", _ws(course, lab) + "/tree")


@router.get("/api/labs/{course_id}/{lab_id}/file")
async def read_file(request: Request, course_id: str, lab_id: str, path: str) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("GET", _ws(course, lab) + "/file", params={"path": path})


@router.put("/api/labs/{course_id}/{lab_id}/file")
async def write_file(request: Request, course_id: str, lab_id: str, path: str, body: ContentIn) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("PUT", _ws(course, lab) + "/file", params={"path": path},
                                   json={"content": body.content})


@router.delete("/api/labs/{course_id}/{lab_id}/file")
async def delete_file(request: Request, course_id: str, lab_id: str, path: str) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("DELETE", _ws(course, lab) + "/file", params={"path": path})


@router.post("/api/labs/{course_id}/{lab_id}/mkdir")
async def mkdir(request: Request, course_id: str, lab_id: str, body: PathIn) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("POST", _ws(course, lab) + "/mkdir", json=body.model_dump())


@router.post("/api/labs/{course_id}/{lab_id}/rename")
async def rename(request: Request, course_id: str, lab_id: str, body: RenameIn) -> Any:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    return await state.runner.call("POST", _ws(course, lab) + "/rename", json=body.model_dump())


@router.post("/api/labs/{course_id}/{lab_id}/check")
async def run_checks(request: Request, course_id: str, lab_id: str) -> dict[str, Any]:
    """Run the lab's checks in the workspace. All passing completes the lab."""
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    env = {"LAB_DIR": str(lab.path), "LAB_ID": lab.id, "COURSE_ID": course.id, "PYTHONDONTWRITEBYTECODE": "1"}
    results = []
    for check in lab.meta.checks:
        timeout = check.timeout or state.settings.check_timeout
        run = await state.runner.call("POST", _ws(course, lab) + "/exec", timeout=timeout + 30,
                                      json={"command": check.run, "timeout": timeout, "env": env})
        passed = run["exit_code"] == 0
        results.append(
            {
                "name": check.name,
                "passed": passed,
                "output": run["output"].strip()[-6000:],
                "timed_out": run["timed_out"],
                "duration_ms": run["duration_ms"],
                "hint_html": render_markdown(check.hint) if check.hint and not passed else None,
            }
        )
    all_passed = bool(results) and all(r["passed"] for r in results)
    with state.db.session() as session:
        ctx = state.context(session)
        row = lab_row(ctx, course.id, lab.id)
        row.attempts = (row.attempts or 0) + 1
        row.last_run_at = ctx.now
        row.last_results = [{"name": r["name"], "passed": r["passed"]} for r in results]
        newly = all_passed and row.completed_at is None
        unassisted = row.hints_revealed == 0 and not row.solution_viewed
        reward = None
        if newly:
            row.completed_at = ctx.now
            rewarder = ctx.rewarder()
            rewarder.add("lab_complete", amount=LAB_XP.get(lab.meta.difficulty, 50), ref=lab.workspace_id,
                         course_id=course.id)
            if unassisted:
                rewarder.add("lab_unassisted", amount=UNASSISTED_BONUS, ref=lab.workspace_id, course_id=course.id)
            reward = rewarder.finish()
    return {"results": results, "passed": all_passed, "completed": newly, "unassisted": unassisted,
            "reward": reward}


@router.post("/api/labs/{course_id}/{lab_id}/hint")
def reveal_hint(request: Request, course_id: str, lab_id: str) -> dict[str, Any]:
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    with state.db.session() as session:
        row = lab_row(state.context(session), course.id, lab.id)
        if row.hints_revealed < len(lab.meta.hints):
            row.hints_revealed += 1
        return {"hints": [render_markdown(h) for h in lab.meta.hints[: row.hints_revealed]],
                "total": len(lab.meta.hints)}


@router.post("/api/labs/{course_id}/{lab_id}/solution")
def solution(request: Request, course_id: str, lab_id: str) -> dict[str, Any]:
    """The reference solution's text files (viewing it forfeits the no-hints bonus)."""
    state = get_state(request)
    course, lab = get_lab(state.catalog, course_id, lab_id)
    files = []
    if lab.solution_dir.is_dir():
        for path in sorted(lab.solution_dir.rglob("*")):
            rel = path.relative_to(lab.solution_dir)
            if not path.is_file() or any(part in HIDDEN_DIRS for part in rel.parts):
                continue
            data = path.read_bytes()
            if len(data) > SOLUTION_MAX_BYTES or b"\x00" in data[:8192]:
                continue
            files.append({"path": rel.as_posix(), "content": data.decode("utf-8", errors="replace")})
    with state.db.session() as session:
        row = lab_row(state.context(session), course.id, lab.id)
        if files:
            row.solution_viewed = True
    return {"files": files}


def _same_origin(websocket: WebSocket) -> bool:
    origin = websocket.headers.get("origin")
    return not origin or urlparse(origin).netloc == websocket.headers.get("host", "")


async def _relay(websocket: WebSocket, course_id: str, lab_id: str, suffix: str) -> None:
    state: AppState = websocket.app.state.cl
    if not _same_origin(websocket):
        await websocket.close(code=4403)
        return
    course = state.catalog.course(course_id)
    lab = course.lab(lab_id) if course else None
    if course is None or lab is None:
        await websocket.close(code=4404)
        return
    await state.runner.proxy_websocket(websocket, _ws(course, lab) + suffix)


@router.websocket("/ws/labs/{course_id}/{lab_id}/terminal")
async def terminal(websocket: WebSocket, course_id: str, lab_id: str) -> None:
    await _relay(websocket, course_id, lab_id, "/terminal")


@router.websocket("/ws/labs/{course_id}/{lab_id}/lsp/{server}")
async def language_server(websocket: WebSocket, course_id: str, lab_id: str, server: str) -> None:
    await _relay(websocket, course_id, lab_id, f"/lsp/{quote(server, safe='')}")

