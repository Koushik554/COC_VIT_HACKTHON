FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY shared ./shared
COPY engine ./engine
COPY agents ./agents
COPY backend ./backend
COPY data ./data
COPY frontend/dev_viewer.html ./frontend/dev_viewer.html
RUN useradd --create-home --uid 10001 warmind && chown -R warmind /app/data
USER warmind
EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
