# syntax=docker/dockerfile:1

# CloudLearn images, wired together by compose.yaml (`docker compose up --build`):
#
#   target "app"     the web app: lessons, reviews, exams, progress, the lab pages
#   target "runner"  the lab runner: terminals, language servers and checks, with
#                    Terraform, terraform-ls, AWS CLI v2, boto3 and basedpyright
#
# Both images run as an unprivileged user with uid 1000 and share no files except the
# course folders (read-only) and the runner secret.

ARG PYTHON_IMAGE=python:3.13-slim-trixie
# Also published on Docker Hub as astral/uv:0.11.
ARG UV_IMAGE=ghcr.io/astral-sh/uv:0.11

FROM ${UV_IMAGE} AS uv

# ------------------------------------------------------------------ browser libraries
# Monaco, xterm.js, Alpine.js and Mermaid from the npm registry, checked against pinned hashes.
FROM ${PYTHON_IMAGE} AS assets
COPY src/cloudlearn/assets.py /tmp/assets.py
RUN python /tmp/assets.py --dest /vendor

# ------------------------------------------------------------------ Python environments
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app

FROM build AS build-app
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev

FROM build AS build-runner
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project --extra runner
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --extra runner

# ------------------------------------------------------------------ lab runner
FROM ${PYTHON_IMAGE} AS runner
# Handy tools for the lab terminal (`aws help` needs groff and less). Set to "" to skip.
ARG EXTRA_PACKAGES="curl git jq less groff-base nano procps unzip bash-completion"
RUN if [ -n "$EXTRA_PACKAGES" ]; then \
        apt-get update \
        && apt-get install -y --no-install-recommends $EXTRA_PACKAGES \
        && rm -rf /var/lib/apt/lists/*; \
    fi
# Terraform, terraform-ls and AWS CLI v2: pinned versions, SHA-256 checked.
COPY docker/install-tools.py /tmp/install-tools.py
RUN python /tmp/install-tools.py && rm /tmp/install-tools.py
RUN useradd --create-home --uid 1000 --shell /bin/bash learner \
    && mkdir -p /workspaces /cache/terraform-plugins /secrets \
    && chown learner:learner /workspaces /cache/terraform-plugins /secrets
COPY --from=build-runner /app /app
COPY courses /courses
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CLOUDLEARN_COURSES_DIRS=/courses \
    CLOUDLEARN_WORKSPACES_DIR=/workspaces \
    TF_PLUGIN_CACHE_DIR=/cache/terraform-plugins \
    TF_PLUGIN_CACHE_MAY_BREAK_DEPENDENCY_LOCK_FILE=true \
    CHECKPOINT_DISABLE=1
USER learner
WORKDIR /workspaces
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8001/health', timeout=4)"]
CMD ["cloudlearn", "runner", "--host", "0.0.0.0", "--port", "8001"]

# ------------------------------------------------------------------ web app (default target)
FROM ${PYTHON_IMAGE} AS app
RUN useradd --create-home --uid 1000 --shell /bin/bash cloudlearn \
    && mkdir -p /data /secrets \
    && chown cloudlearn:cloudlearn /data /secrets
COPY --from=build-app /app /app
COPY --from=assets /vendor /app/src/cloudlearn/web/static/vendor
COPY courses /courses
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    CLOUDLEARN_COURSES_DIRS=/courses \
    CLOUDLEARN_DATA_DIR=/data
USER cloudlearn
WORKDIR /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
CMD ["cloudlearn", "serve", "--host", "0.0.0.0", "--port", "8000"]
