"""SMS provider adapters.

* SimulatedSmsProvider - default. Nothing leaves the server; results are labelled simulated.
* HttpSmsProvider      - generic JSON-over-HTTPS adapter for an SMS gateway (configure SMS_PROVIDER=http,
                         SMS_API_URL, SMS_API_KEY, SMS_SENDER_ID). Adapt `_payload` / `_parse` to the chosen
                         gateway's API. Not exercised against a real gateway in this prototype.
Credentials are read from the environment on the server only and are never sent to the frontend.
"""
from __future__ import annotations

import json
import logging
import uuid
from dataclasses import dataclass
from urllib import error, request

from app.core.config import get_settings

log = logging.getLogger(__name__)


@dataclass
class SendResult:
    status: str                      # SENT | FAILED
    provider: str
    message_id: str | None = None
    error: str = ""
    simulated: bool = True


class SimulatedSmsProvider:
    name = "sms-simulator"
    simulated = True

    def send(self, phone: str, text: str, sender: str = "") -> SendResult:
        if phone.endswith("0099"):
            return SendResult("FAILED", self.name, None, "Simulated delivery failure (test number)")
        return SendResult("SENT", self.name, f"SIM-{uuid.uuid4().hex[:12]}")


class HttpSmsProvider:
    name = "sms-http"
    simulated = False

    def __init__(self, url: str, api_key: str, sender: str, timeout: float = 10.0) -> None:
        if not url.lower().startswith("https://"):
            raise ValueError("SMS_API_URL must use HTTPS")
        self.url, self.api_key, self.sender, self.timeout = url, api_key, sender, timeout

    def _payload(self, phone: str, text: str) -> dict:
        return {"to": phone, "from": self.sender, "text": text}

    @staticmethod
    def _parse(body: bytes) -> str | None:
        try:
            data = json.loads(body or b"{}")
        except ValueError:
            return None
        return str(data.get("message_id") or data.get("id") or "") or None

    def send(self, phone: str, text: str, sender: str = "") -> SendResult:
        req = request.Request(self.url, data=json.dumps(self._payload(phone, text)).encode(), method="POST",
                              headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.api_key}"})
        try:
            with request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310 - HTTPS enforced above
                return SendResult("SENT", self.name, self._parse(resp.read()), simulated=False)
        except error.HTTPError as exc:
            return SendResult("FAILED", self.name, None, f"Gateway HTTP {exc.code}", simulated=False)
        except (error.URLError, TimeoutError, OSError) as exc:
            return SendResult("FAILED", self.name, None, f"Gateway unreachable: {type(exc).__name__}", simulated=False)


def provider_status() -> dict:
    s = get_settings()
    configured = s.sms_provider == "http" and bool(s.sms_api_url and s.sms_api_key)
    live = configured and not s.notifications_demo_mode
    return {"provider": "http" if configured else "simulation", "configured": configured, "live": live,
            "demo_mode": s.notifications_demo_mode, "sender_id_set": bool(s.sms_sender_id),
            "note": "Real SMS sending is enabled." if live else
            "Simulation mode - no SMS is sent to any phone. Configure SMS_PROVIDER=http, SMS_API_URL, SMS_API_KEY "
            "and set NOTIFICATIONS_DEMO_MODE=false to enable a real gateway."}


def get_sms_provider(recipient_simulated: bool):
    """Simulated recipients always use the simulator, whatever the configuration."""
    s = get_settings()
    st = provider_status()
    if recipient_simulated or not st["live"]:
        return SimulatedSmsProvider()
    return HttpSmsProvider(s.sms_api_url, s.sms_api_key, s.sms_sender_id)
