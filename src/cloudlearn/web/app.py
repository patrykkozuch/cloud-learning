"""The CloudLearn web application (knowledge module, labs UI, proxy to the runner)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jinja2 import Environment
from markupsafe import Markup
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from cloudlearn import __version__
from cloudlearn.assets import assets_present
from cloudlearn.config import Settings, get_settings
from cloudlearn.content.loader import Catalog, CatalogManager
from cloudlearn.content.markdown import pygments_css, render_markdown
from cloudlearn.db import Database
from cloudlearn.learning.context import LearningContext
from cloudlearn.learning.gamification import Streak, level_info, total_xp, xp_on_day
from cloudlearn.learning.review import queue_summary
from cloudlearn.web.icons import ICONS_JSON, icon
from cloudlearn.web.runner_client import RunnerClient, RunnerError

log = logging.getLogger("cloudlearn.web")

WEB_DIR = Path(__file__).parent
STATIC_DIR = WEB_DIR / "static"
VENDOR_DIR = STATIC_DIR / "vendor"
TEMPLATES_DIR = WEB_DIR / "templates"


@dataclass
class AppState:
    settings: Settings
    db: Database
    catalogs: CatalogManager
    runner: RunnerClient
    templates: Jinja2Templates

    @property
    def catalog(self) -> Catalog:
        return self.catalogs.get()

    def context(self, session: Session) -> LearningContext:
        return LearningContext.create(session, self.catalog, self.settings.tz)


def get_state(request: Request) -> AppState:
    return request.app.state.cl


# --------------------------------------------------------------------------- templates


def _static_url(path: str) -> str:
    try:
        stamp = int((STATIC_DIR / path).stat().st_mtime)
    except OSError:
        stamp = 0
    return f"/static/{path}?v={__version__}.{stamp}"


def _local(value: datetime | None, tz: ZoneInfo) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(tz)


def setup_templates(env: Environment) -> None:
    env.globals.update(static_url=_static_url, version=__version__, icon=icon, icons_json=Markup(ICONS_JSON))
    env.filters["num"] = lambda v: f"{int(v or 0):,}"
    env.filters["pct"] = lambda v: "—" if v is None else f"{round(v)}%"
    env.filters["markdown"] = lambda text, inline=False: Markup(render_markdown(text or "", inline=inline))

    def fmt_date(value: Any, tz: ZoneInfo | None = None) -> str:
        if value is None:
            return "—"
        if isinstance(value, str):
            value = datetime.fromisoformat(value)
        if isinstance(value, datetime) and tz is not None:
            value = _local(value, tz)
        return f"{value.day} {value:%b %Y}"

    def fmt_datetime(value: datetime | None, tz: ZoneInfo) -> str:
        local = _local(value, tz)
        return "—" if local is None else f"{local.day} {local:%b %Y, %H:%M}"

    def ago(value: datetime | None, now: datetime) -> str:
        if value is None:
            return "never"
        if value.tzinfo is None:
            value = value.replace(tzinfo=UTC)
        seconds = (now - value).total_seconds()
        for unit, size in (("day", 86400), ("hour", 3600), ("minute", 60)):
            if seconds >= size:
                n = int(seconds // size)
                return f"{n} {unit}{'s' if n != 1 else ''} ago"
        return "just now"

    env.filters["date"] = fmt_date
    env.filters["datetime"] = fmt_datetime
    env.filters["ago"] = ago


def chrome(ctx: LearningContext) -> dict[str, Any]:
    """Numbers shown in the header of every page."""
    total = total_xp(ctx.session)
    summary = queue_summary(ctx)
    return {
        "total_xp": total,
        "level": level_info(total),
        "streak": Streak.load(ctx.session).display(ctx.today),
        "daily_xp": xp_on_day(ctx.session, ctx.today),
        "daily_goal": ctx.prefs.daily_goal_xp,
        "due": summary.due,
        "new_today": min(summary.new_available, summary.new_left_today),
    }


def render(request: Request, ctx: LearningContext, template: str, status_code: int = 200, **data: Any) -> HTMLResponse:
    state = get_state(request)
    catalog = ctx.catalog
    context = {
        "chrome": chrome(ctx),
        "prefs": ctx.prefs,
        "tz": ctx.tz,
        "now": ctx.now,
        "today": ctx.today,
        "nav_courses": catalog.sorted_courses,
        "content_errors": len(catalog.errors),
        "assets_ok": assets_present(VENDOR_DIR),
        "path": request.url.path,
        **data,
    }
    return state.templates.TemplateResponse(request, template, context, status_code=status_code)


# --------------------------------------------------------------------------- app


def create_app(settings: Settings | None = None) -> FastAPI:
    from cloudlearn.web.routes import api, labs, pages  # noqa: PLC0415 - avoid import cycles

    settings = settings or get_settings()
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
    setup_templates(templates.env)
    state = AppState(
        settings=settings,
        db=Database(settings.database_url),
        catalogs=CatalogManager(settings.course_roots, settings.content_reload_interval),
        runner=RunnerClient(settings.runner_url, settings.resolve_runner_token),
        templates=templates,
    )
    catalog = state.catalog
    log.info("loaded %d course(s) from %s", len(catalog.courses), ", ".join(map(str, settings.course_roots)))
    for error in catalog.errors:
        log.warning("content: %s", error)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):  # noqa: ANN202
        yield
        await state.runner.close()

    app = FastAPI(
        title="CloudLearn", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.state.cl = state

    @app.middleware("http")
    async def same_origin_writes(request: Request, call_next):  # noqa: ANN001, ANN202
        """Refuse state-changing requests sent by other web sites (CSRF)."""
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            site = request.headers.get("sec-fetch-site")
            origin = request.headers.get("origin")
            if (site and site not in ("same-origin", "none")) or (
                origin and urlparse(origin).netloc != request.headers.get("host", "")
            ):
                return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
        return await call_next(request)

    if "*" not in settings.allowed_host_list:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_host_list)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")
    app.include_router(pages.router)
    app.include_router(api.router)
    app.include_router(labs.router)

    css = pygments_css()

    @app.get("/assets/pygments.css", include_in_schema=False)
    async def pygments() -> Response:
        return Response(css, media_type="text/css", headers={"Cache-Control": "max-age=3600"})

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        return {"ok": True, "version": __version__}

    @app.exception_handler(RunnerError)
    async def runner_error(_request: Request, exc: RunnerError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status if 400 <= exc.status < 600 else 502)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> Response:
        if request.url.path.startswith(("/api/", "/static/", "/assets/", "/course-assets/")):
            return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
        with state.db.session() as session:
            ctx = state.context(session)
            return render(request, ctx, "error.html", status_code=exc.status_code, status=exc.status_code,
                          message=exc.detail)

    return app
