# Image for the weather service. Build: docker build -t hiking-weather:dev .
# Note: in a Dockerfile only lines that START with # are comments.

# Small official Python image (Debian without extras): fewer MB to pull, fewer packages to patch.
FROM python:3.12-slim

# Copy the uv binary from its official image (pinned to the version we use locally).
COPY --from=ghcr.io/astral-sh/uv:0.13.0 /uv /usr/local/bin/uv

# Use the Python that comes with the base image; never let uv download another one.
ENV UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# 1) Dependencies first. This layer is rebuilt only when pyproject.toml/uv.lock change,
#    so changing app code does not reinstall all packages (Docker layer caching).
#    --frozen: install exactly what uv.lock says (fail instead of re-resolving)
#    --no-dev: skip pytest, ruff, ...   --no-install-project: only deps, our code comes next
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# 2) Our code. Changes often, so it comes last.
#    migrations + alembic.ini: so "alembic upgrade head" can run from this image (Compose/K8s).
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./

# Put the venv created by uv sync first on PATH, so "uvicorn", "alembic", "python" are the venv's.
ENV PATH="/app/.venv/bin:$PATH"

# Don't run as root: if the app is ever compromised, the attacker is not root in the container.
# A numeric id needs no user account in the image and lets K8s verify "runAsNonRoot".
USER 10001

# Documentation only: the real port mapping is done by "docker run -p" or a K8s Service.
EXPOSE 8000

# 0.0.0.0 = listen on all network interfaces. The default 127.0.0.1 would only accept
# connections from inside the container itself.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
