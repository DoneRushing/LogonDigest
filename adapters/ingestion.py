"""Fail closed at each stage of the existing optional submission."""

import json
import time
from pathlib import Path
from typing import Any

from logondigest.config import local_path, require_https
from logondigest.exceptions import IngestionError

from .transport import http

# BloodHound CE JOB_STATUS_MAP in bh-shared-ui/src/utils/jobs.ts.
_SUCCESS = {"2", "complete", "completed", "done"}
_PENDING = {"0", "1", "6", "7", "ready", "running", "ingesting", "analyzing", "pending"}


def completed(job: dict[str, Any]) -> bool:
    """An ID or a successful HTTP request says nothing about the final outcome."""
    statuses = {
        str(job[k]).strip().lower()
        for k in ("status", "status_message")
        if job.get(k) is not None and str(job[k]).strip()
    }
    if job.get("failed_files", 0) not in (0, "0"):
        raise IngestionError("The ingestion reported failed files.")
    if statuses and statuses <= _SUCCESS:
        return True
    if statuses and statuses <= _PENDING:
        return False
    raise IngestionError("Ingestion failed, incomplete or unrecognized job status.")


def _require_ok(step: str, response: tuple[int, bytes]) -> bytes:
    code, body = response
    if not 200 <= code < 300:
        # Never echo an API response, token or server-provided error to stdout.
        raise IngestionError(f"{step} failed (HTTP {code}).")
    return body


def _data(raw: bytes) -> Any:
    try:
        return json.loads(raw)["data"]
    except (ValueError, KeyError, TypeError):
        raise IngestionError("Malformed response from the API.") from None


def bh_login(base: str, user: str, secret: str) -> str:
    body = json.dumps({"login_method": "secret", "username": user, "secret": secret}).encode()
    response = http(base + "/api/v2/login", "POST", body, {"Content-Type": "application/json"})
    data = _data(_require_ok("Authentication", response))
    token = data.get("session_token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token.strip():
        raise IngestionError("API did not return a session token.")
    return token


def bh_install_schema(base: str, token: str, schema_path: Path) -> None:
    try:
        body = local_path(schema_path).read_bytes()
    except OSError:
        raise IngestionError("Cannot read the extension schema.") from None
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    status, _ = http(base + "/api/v2/extensions", "PUT", body, headers)
    if status not in (200, 201):
        raise IngestionError(f"Extension installation unconfirmed (HTTP {status}).")


def multipart(name: str, data: bytes, ctype: str) -> tuple[bytes, str]:
    if any(c in name for c in '"\r\n'):
        raise IngestionError("Invalid archive name.")
    boundary = "----logondigest%d" % int(time.time() * 1000)
    head = (
        '--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\n'
        "Content-Type: %s\r\n\r\n" % (boundary, name, ctype)
    ).encode()
    tail = ("\r\n--%s--\r\n" % boundary).encode()
    return head + data + tail, "multipart/form-data; boundary=" + boundary


def bh_upload(base: str, token: str, name: str, data: bytes) -> None:
    require_https(base)
    hdr = {"Authorization": "Bearer " + token}
    endpoint = base + "/api/v2/file-upload"
    body, ct = multipart(name, data, "application/json")
    raw = _require_ok("Starting ingestion", http(endpoint + "/start", "POST", b"", hdr))
    info = _data(raw)
    job = info.get("id") if isinstance(info, dict) else None
    if not str(job).isascii() or not str(job).isdecimal() or int(job) <= 0:
        raise IngestionError("Missing or invalid job ID.")
    url = f"{endpoint}/{job}"
    _require_ok("Sending file", http(url, "POST", body, {**hdr, "Content-Type": ct}))
    _require_ok("Closing job", http(url + "/end", "POST", b"", hdr))
    for _ in range(10):
        time.sleep(3)
        jobs = _data(_require_ok("Checking job", http(endpoint, "GET", None, hdr)))
        if not isinstance(jobs, list) or not all(isinstance(item, dict) for item in jobs):
            raise IngestionError("Invalid job list.")
        matched = [item for item in jobs if str(item.get("id")) == str(job)]
        if len(matched) > 1:
            raise IngestionError("Ambiguous job status.")
        if matched and completed(matched[0]):
            return
    raise IngestionError("Ingestion unconfirmed after 10 status checks.")
