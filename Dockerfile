FROM python:3.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/home/app/.cache/huggingface
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY auth/ auth/
COPY config/ config/
COPY alembic.ini ./
COPY alembic/ alembic/
COPY frontend/*.py frontend/
# The backend serves the API only; the frontend image owns the static UI.
COPY graph/ graph/
COPY ingestion/ ingestion/
COPY learning/ learning/
COPY infrastructure/ infrastructure/
COPY llm/ llm/
COPY mastery/ mastery/
COPY memory/ memory/
COPY quiz/ quiz/
COPY trading/ trading/
COPY data/concepts.json data/concepts.json
COPY main.py ./
RUN useradd --create-home --uid 10001 app \
    && mkdir -p /app/data /home/app/.cache/huggingface \
    && chown -R app:app /app/data /home/app
USER app
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "frontend.server:app", "--host", "0.0.0.0", "--port", "8000"]
