
#!/usr/bin/env python3
"""Start IITM Infrastructure Intelligence on the local network."""

import argparse
import os
import socket

from backend.app import create_app


def get_local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=5000)
    args = ap.parse_args()

    app = create_app()
    local_ip = get_local_ip()

    if not os.environ.get("IITM_EDIT_TOKEN") and os.environ.get("IITM_READ_ONLY") != "1":
        print("WARNING: Editing is enabled without IITM_EDIT_TOKEN.")
        print("Set a strong IITM_EDIT_TOKEN before allowing network access.")

    print("\nIITM Infrastructure Intelligence")
    print("--------------------------------")
    print(f"Local:   http://127.0.0.1:{args.port}")
    print(f"Network: http://{local_ip}:{args.port}")
    print("--------------------------------")
    print("Ensure Windows Firewall allows this port.")
    print("Do not expose this development server directly to the public internet.\n")

    app.run(
        host=args.host,
        port=args.port,
        debug=False,
        threaded=True
    )
