FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    DB_PATH=/data/queue.db

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# volume Railway di-mount ke /data (bikin manual di dashboard)
RUN mkdir -p /data

EXPOSE 8080

CMD ["python", "run.py"]
