FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TZ=Asia/Shanghai \
    WORKPULSE_DATA_DIR=/data \
    WORKPULSE_HOST=0.0.0.0 \
    WORKPULSE_PORT=8787

WORKDIR /app

COPY server /app/server
COPY agent /app/agent
COPY scripts /app/scripts
COPY pyproject.toml LICENSE README.md /app/

RUN mkdir -p /data && chmod 700 /data

EXPOSE 8787

CMD ["python3", "-m", "server"]
