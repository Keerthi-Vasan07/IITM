#!/usr/bin/env python3
"""Start the IITM Infrastructure Intelligence server:  python run.py [--host H] [--port P]"""
import argparse

from backend.app import create_app

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5000)
    args = ap.parse_args()
    app = create_app()
    print(f"IITM Infrastructure Intelligence -> http://{args.host}:{args.port}")
    app.run(host=args.host, port=args.port, debug=False, threaded=True)
