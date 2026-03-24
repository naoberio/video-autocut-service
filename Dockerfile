FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PORT=8000

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg build-essential \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/requirements.txt

COPY app /app/app
COPY config.yaml /app/config.yaml

RUN mkdir -p /app/workspace/projects /app/downloads /app/input /app/output /app/debug

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.interfaces.api:app --host 0.0.0.0 --port ${PORT:-8000}"]
