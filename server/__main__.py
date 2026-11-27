"""CLI entrypoint to run the WorkPulse central server."""
import argparse
import signal
import sys

from .app import create_server
from .config import ServerConfig


def main() -> None:
    parser = argparse.ArgumentParser(description="WorkPulse Central Server")
    parser.add_argument("--host", default=None, help="Bind address (default from env or 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Port (default from env or 8787)")
    parser.add_argument("--data-dir", default=None, help="Data directory for SQLite & secret key")
    parser.add_argument("--public-url", default=None, help="Public URL for onboarding commands")
    parser.add_argument("--admin-password", default=None, help="Bootstrap admin password on first run")
    args = parser.parse_args()

    cfg = ServerConfig.from_env(
        host=args.host,
        port=args.port,
        data_dir=args.data_dir,
        public_url=args.public_url,
        admin_password=args.admin_password,
    )
    httpd, _, stop_event = create_server(cfg)

    def shutdown_handler(_signum, _frame):
        stop_event.set()
        httpd.shutdown()
        sys.exit(0)

    signal.signal(signal.SIGTERM, shutdown_handler)
    signal.signal(signal.SIGINT, shutdown_handler)

    print(f"WorkPulse server listening on http://{cfg.host}:{cfg.port} (data: {cfg.data_dir})", flush=True)
    try:
        httpd.serve_forever()
    finally:
        stop_event.set()
        httpd.server_close()


if __name__ == "__main__":
    main()
