"""Tell Rob (only Rob: his phone's notify service) when a message is held for him.

Calls Home Assistant through the Supervisor (the add-on has homeassistant_api: true, so
SUPERVISOR_TOKEN is set). Off when notify_service is blank or there's no token (tests, a PC).
Runs on a thread so a slow HA never holds up the phone's reply.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import urllib.request

log = logging.getLogger(__name__)
CORE_API = "http://supervisor/core/api"
PANEL = "/hassio/ingress/local_stair_tree_messages"   # tapping opens Tree messages


def held(service: str, msg_id: int, text: str, reason: str) -> threading.Thread | None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not service or not token or "." not in service:
        return None
    domain, name = service.split(".", 1)
    body = {"title": "Tree message waiting", "message": f"#{msg_id}: {text}\n({reason})",
            "data": {"tag": f"tree-message-{msg_id}", "group": "tree-messages",
                     "clickAction": PANEL, "url": PANEL, "channel": "Tree messages"}}

    def send() -> None:
        req = urllib.request.Request(f"{CORE_API}/services/{domain}/{name}", data=json.dumps(body).encode(),
                                     headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        try:
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:
            log.warning("notify for message %s failed: %s", msg_id, e)

    t = threading.Thread(target=send, name="notify", daemon=True)
    t.start()
    return t
