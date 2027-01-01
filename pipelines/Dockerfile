FROM python:3.12-slim

WORKDIR /app

COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY pipelines /app/pipelines
COPY backend /app/backend
COPY ai /app/ai
COPY docs /app/docs

CMD ["python", "pipelines/sync_data.py"]
