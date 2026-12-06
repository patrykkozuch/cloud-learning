"""Command-line interface.

    cloudlearn dev            app + lab runner in one process (local development)
    cloudlearn serve          the web app only
    cloudlearn runner         the lab runner only (terminals, language servers, checks)
    cloudlearn validate       check course folders for mistakes
    cloudlearn new-course ID  create a course skeleton
    cloudlearn new-lab COURSE_DIR ID   add a lab to a course
    cloudlearn fetch-assets   download the browser libraries (Monaco, xterm.js, ...)
"""

from __future__ import annotations

import argparse
import asyncio
import os
import secrets
import sys
from pathlib import Path

from cloudlearn import __version__


def _server(app: object, host: str, port: int, log_level: str):
    import uvicorn

    config = uvicorn.Config(app, host=host, port=port, log_level=log_level, ws_ping_interval=20, ws_ping_timeout=30)
    return uvicorn.Server(config)


def _configure_logging(level: str) -> None:
    """Print the app's own log messages like uvicorn's, at the same level."""
    import logging

    from uvicorn.logging import DefaultFormatter

    handler = logging.StreamHandler()
    handler.setFormatter(DefaultFormatter("%(levelprefix)s %(name)s: %(message)s"))
    logger = logging.getLogger("cloudlearn")
    logger.handlers[:] = [handler]
    logger.setLevel(level.upper())
    logger.propagate = False


def _check_assets() -> None:
    from cloudlearn.assets import assets_present

    if not assets_present():
        print(
            "warning: browser libraries are missing; the editor and charts will not work.\n"
            "         Run `cloudlearn fetch-assets` (or `uv run cloudlearn fetch-assets`) once.",
            file=sys.stderr,
        )


def cmd_serve(args: argparse.Namespace) -> int:
    from cloudlearn.web.app import create_app

    _configure_logging(args.log_level)
    _check_assets()
    _server(create_app(), args.host, args.port, args.log_level).run()
    return 0


def cmd_runner(args: argparse.Namespace) -> int:
    from cloudlearn.runner.app import create_runner_app

    _configure_logging(args.log_level)
    _server(create_runner_app(), args.host, args.port, args.log_level).run()
    return 0


def cmd_dev(args: argparse.Namespace) -> int:
    """Run the app and the runner side by side, sharing one settings object."""
    from cloudlearn.config import Settings
    from cloudlearn.runner.app import create_runner_app
    from cloudlearn.web.app import create_app

    _configure_logging(args.log_level)
    _check_assets()
    settings = Settings()
    update = {"runner_url": f"http://127.0.0.1:{args.runner_port}"}
    if not settings.runner_token:
        # A per-run secret, so no other local program or web page can drive the runner.
        update["runner_token"] = secrets.token_urlsafe(24)
    settings = settings.model_copy(update=update)
    app = _server(create_app(settings), args.host, args.port, args.log_level)
    runner = _server(create_runner_app(settings), "127.0.0.1", args.runner_port, args.log_level)
    print(f"CloudLearn {__version__}: http://{'localhost' if args.host in ('127.0.0.1', '0.0.0.0') else args.host}:{args.port}")
    print(f"  courses:  {', '.join(str(p) for p in settings.course_roots)}")
    print(f"  data:     {settings.data_dir}")
    print(f"  AWS mock: {settings.cloud_endpoint or 'disabled'}")

    async def both() -> None:
        tasks = [asyncio.create_task(app.serve()), asyncio.create_task(runner.serve())]
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        # One stopped (Ctrl+C or an error): stop the other one too.
        app.should_exit = runner.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)
        for task in done:
            task.result()

    asyncio.run(both())
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    from cloudlearn.config import get_settings
    from cloudlearn.content.loader import load_catalog

    roots = [Path(p).resolve() for p in args.paths] or get_settings().course_roots
    catalog = load_catalog(roots)
    for course in catalog.sorted_courses:
        items = len(course.items)
        print(
            f"✓ {course.id}: {len(course.modules)} modules, {len(course.lessons)} lessons, "
            f"{items} cards/questions, {len(course.labs)} labs"
        )
    for error in catalog.errors:
        print(f"✗ {error}", file=sys.stderr)
    if not catalog.courses and not catalog.errors:
        print(f"No courses found in {', '.join(str(r) for r in roots)}", file=sys.stderr)
        return 1
    return 1 if catalog.errors else 0


def cmd_new_course(args: argparse.Namespace) -> int:
    from cloudlearn.config import get_settings
    from cloudlearn.content.scaffold import create_course

    parent = Path(args.dir) if args.dir else get_settings().course_roots[0]
    parent.mkdir(parents=True, exist_ok=True)
    try:
        folder = create_course(parent, args.id, args.title)
    except (ValueError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Created {folder}\nEdit course.yaml, then open the app: the course appears automatically.")
    return 0


def cmd_new_lab(args: argparse.Namespace) -> int:
    from cloudlearn.content.scaffold import create_lab

    course_dir = Path(args.course_dir)
    if not (course_dir / "course.yaml").is_file():
        print(f"error: {course_dir} is not a course folder (no course.yaml)", file=sys.stderr)
        return 1
    try:
        folder = create_lab(course_dir, args.id, args.title)
    except (ValueError, FileExistsError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Created {folder}")
    return 0


def cmd_fetch_assets(args: argparse.Namespace) -> int:
    from cloudlearn.assets import DEFAULT_DEST, fetch_assets

    fetch_assets(Path(args.dest) if args.dest else DEFAULT_DEST, force=args.force)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="cloudlearn", description="Self-hosted cloud & IaC learning platform.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def server_args(p: argparse.ArgumentParser, port: int) -> None:
        p.add_argument("--host", default=os.environ.get("CLOUDLEARN_HOST", "127.0.0.1"))
        p.add_argument("--port", type=int, default=port)
        p.add_argument("--log-level", default="info", choices=["critical", "error", "warning", "info", "debug"])

    p = sub.add_parser("dev", help="run the app and the lab runner together (local use)")
    server_args(p, 8000)
    p.add_argument("--runner-port", type=int, default=8001)
    p.set_defaults(func=cmd_dev)

    p = sub.add_parser("serve", help="run the web app")
    server_args(p, 8000)
    p.set_defaults(func=cmd_serve)

    p = sub.add_parser("runner", help="run the lab runner (terminals, language servers, checks)")
    server_args(p, 8001)
    p.set_defaults(func=cmd_runner)

    p = sub.add_parser("validate", help="check course folders for errors")
    p.add_argument("paths", nargs="*", help="course folders or folders of courses (default: CLOUDLEARN_COURSES_DIRS)")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("new-course", help="create a course skeleton")
    p.add_argument("id", help="folder name / id, e.g. aws-sysops")
    p.add_argument("--title")
    p.add_argument("--dir", help="parent folder (default: the first course folder)")
    p.set_defaults(func=cmd_new_course)

    p = sub.add_parser("new-lab", help="add a lab skeleton to a course")
    p.add_argument("course_dir", help="the course folder")
    p.add_argument("id", help="lab id, e.g. s3-versioning")
    p.add_argument("--title")
    p.set_defaults(func=cmd_new_lab)

    p = sub.add_parser("fetch-assets", help="download Monaco, xterm.js, Alpine.js and Mermaid")
    p.add_argument("--dest")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=cmd_fetch_assets)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        return 130
