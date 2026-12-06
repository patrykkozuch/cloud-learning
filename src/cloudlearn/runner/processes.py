"""Running commands and interactive terminals inside lab workspaces."""

from __future__ import annotations

import asyncio
import contextlib
import fcntl
import json
import logging
import os
import re
import signal
import struct
import subprocess
import sys
import tempfile
import termios
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("cloudlearn.runner")

ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07")
MAX_OUTPUT_CHARS = 20_000
SCROLLBACK_BYTES = 256_000
IDLE_TERMINAL_SECONDS = 30 * 60

RCFILE = r"""
[ -f /etc/bash.bashrc ] && . /etc/bash.bashrc
[ -f /usr/share/bash-completion/bash_completion ] && . /usr/share/bash-completion/bash_completion
export PS1='\[\e[1;36m\]lab\[\e[0m\]:\[\e[1;34m\]\W\[\e[0m\]\$ '
alias tf=terraform
alias ll='ls -alF'
alias ls='ls --color=auto'
command -v terraform >/dev/null && complete -C terraform terraform tf
command -v aws_completer >/dev/null && complete -C aws_completer aws
printf '\e[2mCloudLearn lab terminal · AWS endpoint: %s · region: %s\e[0m\n' "${AWS_ENDPOINT_URL:-real AWS}" "${AWS_REGION:-?}"
"""


def base_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    venv_bin = str(Path(sys.executable).parent)
    if venv_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = venv_bin + os.pathsep + env.get("PATH", "")
    env.setdefault("TF_IN_AUTOMATION", "1")
    env.pop("VIRTUAL_ENV_PROMPT", None)
    for key in ("CLOUDLEARN_RUNNER_TOKEN",):
        env.pop(key, None)
    if extra:
        env.update(extra)
    return env


def cloud_env(endpoint: str) -> dict[str, str]:
    """Point AWS tools at the emulator. Variables already set in the environment win."""
    if not endpoint:
        return {}
    defaults = {
        "AWS_ENDPOINT_URL": endpoint,
        "AWS_ACCESS_KEY_ID": "test",
        "AWS_SECRET_ACCESS_KEY": "test",
        "AWS_REGION": "us-east-1",
        "AWS_DEFAULT_REGION": "us-east-1",
    }
    if os.environ.get("AWS_PROFILE"):
        del defaults["AWS_ACCESS_KEY_ID"], defaults["AWS_SECRET_ACCESS_KEY"]
    return {key: value for key, value in defaults.items() if not os.environ.get(key)}


def prepare_environment() -> None:
    """Create folders that tools expect to exist (e.g. the Terraform plugin cache)."""
    cache = os.environ.get("TF_PLUGIN_CACHE_DIR")
    if cache:
        Path(cache).mkdir(parents=True, exist_ok=True)


def strip_ansi(text: str) -> str:
    return ANSI_RE.sub("", text)


async def run_command(command: str, cwd: Path, env: dict[str, str], timeout: float) -> dict[str, Any]:
    started = time.monotonic()
    proc = await asyncio.create_subprocess_exec(
        "bash",
        "-c",
        command,
        cwd=str(cwd),
        env=env,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        start_new_session=True,
    )
    timed_out = False
    try:
        output, _ = await asyncio.wait_for(proc.communicate(), timeout)
    except TimeoutError:
        timed_out = True
        with contextlib.suppress(ProcessLookupError):
            os.killpg(proc.pid, signal.SIGKILL)
        output, _ = await proc.communicate()
    text = strip_ansi(output.decode("utf-8", errors="replace"))
    if len(text) > MAX_OUTPUT_CHARS:
        text = "…(output truncated)…\n" + text[-MAX_OUTPUT_CHARS:]
    return {
        "exit_code": proc.returncode if not timed_out else None,
        "output": text,
        "timed_out": timed_out,
        "duration_ms": int((time.monotonic() - started) * 1000),
    }


# --------------------------------------------------------------------------- terminals


class TerminalSession:
    """A bash shell on a pseudo-terminal. Output is fanned out to attached clients."""

    def __init__(self, key: str, cwd: Path, env: dict[str, str], rcfile: Path):
        self.key = key
        self.master_fd, slave_fd = os.openpty()
        env = {**env, "TERM": "xterm-256color", "COLORTERM": "truecolor"}
        # `setsid -c` makes the pty the controlling terminal, so job control works.
        self.proc = subprocess.Popen(
            ["setsid", "-c", "bash", "--rcfile", str(rcfile), "-i"],
            stdin=slave_fd,
            stdout=slave_fd,
            stderr=slave_fd,
            cwd=str(cwd),
            env=env,
            close_fds=True,
        )
        os.close(slave_fd)
        os.set_blocking(self.master_fd, False)
        self.scrollback = bytearray()
        self.queues: set[asyncio.Queue[bytes | None]] = set()
        self.alive = True
        self.last_seen = time.monotonic()
        self._loop = asyncio.get_running_loop()
        self._loop.add_reader(self.master_fd, self._on_output)

    def _on_output(self) -> None:
        try:
            data = os.read(self.master_fd, 65536)
        except BlockingIOError:
            return
        except OSError:
            data = b""
        if not data:
            self._finish()
            return
        self.scrollback += data
        if len(self.scrollback) > SCROLLBACK_BYTES:
            del self.scrollback[: len(self.scrollback) - SCROLLBACK_BYTES]
        for queue in list(self.queues):
            queue.put_nowait(data)

    def _finish(self) -> None:
        if not self.alive:
            return
        self.alive = False
        with contextlib.suppress(Exception):
            self._loop.remove_reader(self.master_fd)
        with contextlib.suppress(OSError):
            os.close(self.master_fd)
        for queue in list(self.queues):
            queue.put_nowait(None)

    def attach(self) -> asyncio.Queue[bytes | None]:
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        if self.scrollback:
            queue.put_nowait(bytes(self.scrollback))
        self.queues.add(queue)
        self.last_seen = time.monotonic()
        return queue

    def detach(self, queue: asyncio.Queue[bytes | None]) -> None:
        self.queues.discard(queue)
        self.last_seen = time.monotonic()

    def write(self, data: bytes) -> None:
        if self.alive:
            with contextlib.suppress(OSError):
                os.write(self.master_fd, data)

    def resize(self, rows: int, cols: int) -> None:
        if self.alive and rows > 0 and cols > 0:
            with contextlib.suppress(OSError):
                fcntl.ioctl(self.master_fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    def close(self) -> None:
        if self.proc.poll() is None:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(self.proc.pid, signal.SIGHUP)
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(self.proc.pid, signal.SIGKILL)
        self._finish()


class TerminalManager:
    def __init__(self) -> None:
        self.sessions: dict[str, TerminalSession] = {}
        rc_dir = Path(tempfile.mkdtemp(prefix="cloudlearn-"))
        self.rcfile = rc_dir / "bashrc"
        self.rcfile.write_text(RCFILE)

    def get(self, key: str, cwd: Path, env: dict[str, str]) -> TerminalSession:
        session = self.sessions.get(key)
        if session is None or not session.alive:
            session = TerminalSession(key, cwd, env, self.rcfile)
            self.sessions[key] = session
        return session

    def close(self, key: str) -> None:
        session = self.sessions.pop(key, None)
        if session:
            session.close()

    def reap_idle(self) -> None:
        now = time.monotonic()
        for key, session in list(self.sessions.items()):
            if not session.alive or (not session.queues and now - session.last_seen > IDLE_TERMINAL_SECONDS):
                self.close(key)

    def close_all(self) -> None:
        for key in list(self.sessions):
            self.close(key)


def control_message(raw: str) -> dict[str, Any] | None:
    try:
        message = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return message if isinstance(message, dict) else None
