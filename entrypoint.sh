#!/bin/sh
# Start as root only to give /config to PUID:PGID, then run the app as that user.
set -e
PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
umask 002
if [ "$(id -u)" = "0" ]; then
  mkdir -p /config
  chown -R "$PUID:$PGID" /config
  exec setpriv --reuid="$PUID" --regid="$PGID" --clear-groups python /app/server.py
fi
exec python /app/server.py
