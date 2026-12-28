FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

RUN pip install "torch>=2.6" --index-url https://download.pytorch.org/whl/cpu \
 && pip install "fastapi>=0.110" "uvicorn[standard]>=0.29"

# Unprivileged user, the code belongs to root and is read-only for the app
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin kiosk
COPY backend ./backend
COPY frontend ./frontend
COPY models ./models
COPY scripts ./scripts
# Your own models/base.pt is used if present, otherwise load the base model from torstenalbrecht/ai-lab/mini-llm (SHA-256 checked)
RUN python scripts/fetch_model.py models/base.pt && chmod -R a-w /app

USER 10001
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["uvicorn", "kiosk:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-proxy-headers", "--no-server-header", "--no-access-log", \
     "--ws-max-size", "16384", "--limit-concurrency", "400"]
