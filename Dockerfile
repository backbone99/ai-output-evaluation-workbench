# AI Output Evaluation Workbench — zero-dependency Python app.
# No pip install step is needed: the runtime is the standard library only.
FROM python:3.12-slim

# Run as a non-root user.
RUN useradd --create-home --uid 10001 workbench
WORKDIR /app

COPY app ./app
COPY static ./static

# The SQLite database lives on a volume so data survives container rebuilds.
RUN mkdir -p /data && chown workbench:workbench /data
VOLUME ["/data"]

ENV WORKBENCH_HOST=0.0.0.0 \
    WORKBENCH_PORT=8000 \
    WORKBENCH_DB=/data/workbench.db \
    PYTHONUNBUFFERED=1

USER workbench
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4)" || exit 1

CMD ["python3", "-m", "app"]
