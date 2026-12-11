# fbforge/deploy/Dockerfile
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY fbforge /app/fbforge
COPY config.json /app/config.json

# the telegram bot only needs the stdlib; selenium stays for desktop signups
CMD ["python3", "-m", "fbforge", "telegram", "-c", "/app/config.json"]
