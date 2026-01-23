import json
import time
from typing import Any, Dict

import requests


class WebhookExportError(RuntimeError):
    pass


def send_webhook(payload: Dict[str, Any], config: Dict[str, Any]) -> Dict[str, Any]:
    url = config.get("url")
    if not url:
        raise WebhookExportError("Webhook url missing in destination config")

    headers = config.get("headers") or {}
    timeout_seconds = float(config.get("timeout_seconds", 10))
    max_retries = int(config.get("max_retries", 3))
    backoff_seconds = float(config.get("backoff_seconds", 2))

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            response = requests.post(
                url,
                data=json.dumps(payload),
                headers={"Content-Type": "application/json", **headers},
                timeout=timeout_seconds,
            )
            if 200 <= response.status_code < 300:
                return {"status_code": response.status_code, "response": response.text, "attempts": attempt}
            last_error = f"status={response.status_code} body={response.text}"
        except requests.RequestException as exc:
            last_error = str(exc)

        if attempt < max_retries:
            time.sleep(backoff_seconds * attempt)

    raise WebhookExportError(last_error or "Webhook export failed")
