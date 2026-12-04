FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared ./shared
COPY engine ./engine
COPY agents ./agents
COPY perception ./perception
COPY backend ./backend
COPY data ./data
COPY ml ./ml
COPY frontend/dev_viewer.html ./frontend/dev_viewer.html
RUN useradd --create-home --uid 10001 warmind && chown -R warmind /app/data
USER warmind
ENV WARMIND_ENV=prod PORT=8000
EXPOSE 8000
# Hosting platforms (Render, Railway, HF Spaces...) set $PORT. --proxy-headers takes the visitor's IP from the
# platform's proxy (needed for per-IP rate limits); only the platform's proxy can reach the container.
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
