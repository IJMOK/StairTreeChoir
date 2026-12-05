#!/bin/sh
# Options come from /data/options.json (Config.load); the queue and audio live in /data.
# No --proxy-headers: the review page is allowed only when the request comes straight from
# HA's ingress proxy (172.30.32.2), and forwarded headers would replace that address.
exec python -m uvicorn --factory viewer_messages.app:create_app \
  --host 0.0.0.0 --port 8099 --log-level info
