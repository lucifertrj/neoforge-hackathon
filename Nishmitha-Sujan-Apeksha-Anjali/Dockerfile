FROM python:3.12-slim-trixie AS build
RUN pip install --no-cache-dir uv==0.11.32
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-trixie
RUN useradd --uid 10001 --create-home rpa && install -d -o rpa -g rpa /data
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY corpus ./corpus
COPY evals ./evals
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 \
    RPA_DATA_DIR=/data RPA_RUNS_DIR=/data/runs HF_HOME=/data/huggingface
USER rpa
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
    CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]
ENTRYPOINT ["rpa"]
CMD ["serve", "--host", "0.0.0.0"]
