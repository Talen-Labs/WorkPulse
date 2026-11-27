"""Server configuration loaded from environment variables and CLI flags."""
from dataclasses import dataclass
import os
from pathlib import Path
from zoneinfo import ZoneInfo


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8787
    data_dir: Path = Path(".local-data")
    timezone: str = "Asia/Shanghai"
    public_url: str = ""
    admin_password: str = ""
    repo_root: Path = Path(__file__).resolve().parent.parent

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    @classmethod
    def from_env(cls, **overrides) -> "ServerConfig":
        repo_root = Path(__file__).resolve().parent.parent
        raw_dir = overrides.get("data_dir") or os.environ.get("WORKPULSE_DATA_DIR")
        data_dir = Path(raw_dir) if raw_dir else (repo_root / ".local-data")
        raw_port = overrides.get("port")
        port = int(raw_port if raw_port is not None else os.environ.get("WORKPULSE_PORT", "8787"))
        return cls(
            host=overrides.get("host") or os.environ.get("WORKPULSE_HOST", "127.0.0.1"),
            port=port,
            data_dir=data_dir.resolve(),
            timezone=overrides.get("timezone") or os.environ.get("TZ", "Asia/Shanghai"),
            public_url=(overrides.get("public_url") or os.environ.get("WORKPULSE_PUBLIC_URL", "")).rstrip("/"),
            admin_password=overrides.get("admin_password") or os.environ.get("WORKPULSE_ADMIN_PASSWORD", ""),
            repo_root=repo_root,
        )
