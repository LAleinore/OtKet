"""Push / in-app channels.

* in_app: a real notification inside FireGuard 360 (Notification row + WebSocket broadcast). Users with the
  app open also get a browser notification if they granted the browser's notification permission.
* push:   Web Push to a closed browser/PWA needs a service-worker subscription and VAPID keys (not
  implemented in this prototype) - it is simulated and labelled as such. A PWA cannot be relied on to
  receive pushes or track location in the background on every platform.
"""
from __future__ import annotations

import uuid

from app.notifications.sms_provider import SendResult


class SimulatedPushProvider:
    name = "push-simulator"
    simulated = True

    def send(self, recipient_id: int, title: str, body: str) -> SendResult:
        return SendResult("SENT", self.name, f"SIM-{uuid.uuid4().hex[:12]}")


def get_push_provider(recipient_simulated: bool):
    return SimulatedPushProvider()


def push_status() -> dict:
    return {"web_push": "simulated", "in_app": "live",
            "note": "Web Push to closed browsers requires VAPID keys and a service-worker subscription (prepared, "
                    "not implemented). In-app alerts are real for users signed in to FireGuard 360."}
