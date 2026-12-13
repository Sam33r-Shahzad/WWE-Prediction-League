"""Best-effort notification to n8n workflow 2 (Path B) after a prediction is
saved. n8n posts the Discord confirmation; Flask never talks to Discord."""
from __future__ import annotations

import logging

import requests

log = logging.getLogger(__name__)
TIMEOUT_SECONDS = 3


def notify_prediction_saved(webhook_url: str, secret: str, payload: dict) -> bool:
    """Returns True if n8n accepted the call. Never raises."""
    if not webhook_url:
        return False
    try:
        resp = requests.post(
            webhook_url,
            json=payload,
            headers={"X-Webhook-Secret": secret},
            timeout=TIMEOUT_SECONDS,
        )
        if resp.status_code >= 400:
            log.warning("n8n prediction webhook returned %s", resp.status_code)
            return False
        return True
    except requests.RequestException as exc:
        log.warning("n8n prediction webhook failed: %s", exc)
        return False
