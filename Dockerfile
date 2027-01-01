FROM ghcr.io/astral-sh/uv:0.13.6 AS uv
FROM python:3.13-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /srv/northbeam
ENV PATH="/srv/northbeam/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 NORTHBEAM_DB=/data/requests.sqlite3
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache && mkdir /data && chown 10001:10001 /data
COPY app/ app/
COPY config/ config/
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=4s --start-period=5s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3)"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
