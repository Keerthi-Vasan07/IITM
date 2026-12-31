#!/usr/bin/env python3
"""Start IITM Infrastructure Intelligence (DC-Infra) on Windows or Linux."""

import argparse
import os
import platform
import socket

from backend.app import create_app
from backend.auth import load_dotenv_file


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


def main() -> None:
    load_dotenv_file()
    default_host = os.environ.get("IITM_HOST", "0.0.0.0")
    default_port = int(os.environ.get("IITM_PORT", "5000"))

    ap = argparse.ArgumentParser(description="Run IITM Infrastructure Intelligence backend")
    ap.add_argument("--host", default=default_host)
    ap.add_argument("--port", type=int, default=default_port)
    args = ap.parse_args()

    app = create_app()
    local_ip = get_local_ip()

    print("\nIITM Infrastructure Intelligence (DC-Infra)")
    print("-------------------------------------------")
    print(f"OS:      {platform.system()} {platform.release()} (Python {platform.python_version()})")
    print(f"Local:   http://127.0.0.1:{args.port}")
    print(f"Network: http://{local_ip}:{args.port}")
    print("-------------------------------------------")
    if platform.system() == "Windows":
        print("Ensure Windows Firewall allows this port if accessing from the LAN.\n")
    else:
        print("Ensure UFW / firewall allows this port if accessing from the LAN.\n")

    app.run(
        host=args.host,
        port=args.port,
        debug=False,
        use_reloader=False,
        threaded=True,
    )


if __name__ == "__main__":
    main()
