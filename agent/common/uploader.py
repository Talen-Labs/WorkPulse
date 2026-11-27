"""HTTP client for enrollment, heartbeat/policy sync, and gzipped batch upload."""
import gzip
import json
import platform
import socket
import urllib.error
import urllib.request

from .config import load_config, save_config, save_policy
from .local_store import LocalStore
from .. import __version__


def _post_json(url: str, body: dict, token: str = "", use_gzip: bool = False, timeout: int = 15) -> dict:
    raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8", "User-Agent": f"WorkPulseAgent/{__version__}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if use_gzip:
        raw = gzip.compress(raw)
        headers["Content-Encoding"] = "gzip"
    req = urllib.request.Request(url, data=raw, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def enroll(server_url: str, invite_code: str, home=None, disclosure_accepted: bool = True) -> dict:
    server = server_url.rstrip("/")
    os_type = {"Darwin": "macOS", "Windows": "Windows", "Linux": "Linux"}.get(platform.system(), platform.system())
    payload = {
        "invite_code": invite_code.strip().upper(),
        "disclosure_accepted": bool(disclosure_accepted),
        "device_name": socket.gethostname(),
        "os_type": os_type,
        "os_version": platform.platform()[:64],
        "agent_version": __version__,
    }
    res = _post_json(f"{server}/api/agent/enroll", payload)
    cfg = load_config(home)
    cfg.update(
        {
            "server_url": server,
            "employee_id": res["employee_id"],
            "employee_name": res["employee_name"],
            "agent_token": res["agent_token"],
            "review_url": res["review_url"],
            "disclosure_accepted": True,
        }
    )
    save_config(cfg, home)
    if res.get("policy"):
        save_policy(res["policy"], home)
    return cfg


def send_heartbeat(cfg: dict, health: dict, home=None) -> dict | None:
    server = (cfg.get("server_url") or "").rstrip("/")
    token = cfg.get("agent_token") or ""
    if not server or not token:
        return None
    res = _post_json(f"{server}/api/agent/heartbeat", health, token=token)
    if isinstance(res.get("policy"), dict):
        save_policy(res["policy"], home)
    return res


def flush_events(cfg: dict, store: LocalStore, batch_size: int = 100) -> int:
    server = (cfg.get("server_url") or "").rstrip("/")
    token = cfg.get("agent_token") or ""
    if not server or not token:
        return 0
    total_sent = 0
    while True:
        batch = store.fetch_pending(limit=batch_size)
        if not batch:
            break
        ids = [item.pop("local_id") for item in batch]
        _post_json(f"{server}/api/agent/events", {"events": batch}, token=token, use_gzip=True)
        store.mark_uploaded(ids)
        total_sent += len(ids)
        if len(batch) < batch_size:
            break
    return total_sent
