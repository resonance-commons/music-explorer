"""Serve a private local explorer or generate an offline synthetic UI demo."""

import argparse
import json
import sys

from .demo import create_demo
from .server import ExplorerServer


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    demo = commands.add_parser("demo", help="Create synthetic UI snapshots, without audio/accounts")
    demo.add_argument("--directory", required=True)
    serve = commands.add_parser("serve", help="Serve explicit snapshots on 127.0.0.1 only")
    serve.add_argument("--catalog", required=True)
    serve.add_argument("--recommendations", required=True)
    serve.add_argument("--feedback", required=True)
    serve.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            print(json.dumps(create_demo(args.directory), allow_nan=False))
            return 0
        if not 0 <= args.port <= 65535:
            raise ValueError("Port must be between 0 and 65535")
        server = ExplorerServer(args.catalog, args.recommendations, args.feedback, port=args.port)
        print(json.dumps({"url": server.url, "private_local_server": True}), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
    except (ValueError, OSError):
        print(
            "music-explorer: invalid or inaccessible local inputs; server not started",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
