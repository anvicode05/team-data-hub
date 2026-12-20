# One image runs everything: the website (default command) and the pipeline / migration
# jobs (Cloud Run Jobs override the command). One thing to build, scan and deploy.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

# Install dependencies first: this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY db ./db
COPY scripts ./scripts

# Don't run as root inside the container.
RUN useradd --create-home appuser
USER appuser

# --proxy-headers: Cloud Run terminates HTTPS in front of us; trust its X-Forwarded-* headers
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
