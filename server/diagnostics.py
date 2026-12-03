from __future__ import annotations

import json

from flask import current_app, has_request_context, request


def log_event(event: str, **fields: object) -> None:
    record = {"event": event, **fields}
    if has_request_context():
        request_id = getattr(request, "request_id", None)
        if request_id:
            record["request_id"] = request_id
    current_app.logger.info(json.dumps(record, sort_keys=True, separators=(",", ":")))
