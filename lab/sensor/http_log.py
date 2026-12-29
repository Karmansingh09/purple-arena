"""mitmproxy addon: record every HTTP flow as a JSON line for the blue team.

Runs inside the sensor container. For each request/response pair it appends one
JSON object to ``$SENSOR_LOG_DIR/<target>.jsonl``. This is the blue team's
traffic feed — full enough to spot injection payloads, credential stuffing,
path traversal and the like, without privileged packet capture.

Bodies are captured but truncated so a large upload cannot blow up the log.
"""

from __future__ import annotations

import json
import os
import time

from mitmproxy import ctx, http

MAX_BODY = 8192  # bytes of request/response body to keep


class HttpLog:
    def __init__(self) -> None:
        self.target = "unknown"
        self.path = "/sensor/unknown.jsonl"

    def load(self, loader) -> None:
        loader.add_option("sensor_target", str, "unknown", "arena target name")

    def configure(self, updated) -> None:
        self.target = ctx.options.sensor_target
        log_dir = os.environ.get("SENSOR_LOG_DIR", "/sensor")
        os.makedirs(log_dir, exist_ok=True)
        self.path = os.path.join(log_dir, f"{self.target}.jsonl")

    def _body(self, message) -> tuple[str, bool]:
        raw = message.raw_content or b""
        truncated = len(raw) > MAX_BODY
        text = raw[:MAX_BODY].decode("utf-8", "replace")
        return text, truncated

    def response(self, flow: http.HTTPFlow) -> None:
        req = flow.request
        resp = flow.response
        req_body, req_trunc = self._body(req)
        rec = {
            "ts": time.time(),
            "target": self.target,
            "client_ip": flow.client_conn.peername[0] if flow.client_conn.peername else None,
            "method": req.method,
            "path": req.path,
            "http_version": req.http_version,
            "req_headers": dict(req.headers),
            "req_body": req_body,
            "req_body_truncated": req_trunc,
            "status": resp.status_code if resp else None,
            "resp_len": len(resp.raw_content or b"") if resp else 0,
            "duration_ms": round((flow.response.timestamp_end - flow.request.timestamp_start) * 1000, 1)
            if resp and flow.response.timestamp_end and flow.request.timestamp_start
            else None,
        }
        try:
            with open(self.path, "a") as fh:
                fh.write(json.dumps(rec) + "\n")
        except OSError as exc:  # pragma: no cover - sensor best-effort
            ctx.log.warn(f"sensor write failed: {exc}")


addons = [HttpLog()]
