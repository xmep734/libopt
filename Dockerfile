FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 CONFIG_DIR=/config MEDIA_ROOT=/data/media/video PORT=34444 PUID=1000 PGID=1000
WORKDIR /app
COPY app/ /app/
COPY entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh && command -v setpriv
EXPOSE 34444
ENTRYPOINT ["/entrypoint.sh"]
