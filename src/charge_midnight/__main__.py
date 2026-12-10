import argparse
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from .diagnostics import benchmark, replay
from .night_register.service import Desk, demo
from .transport import make_server


def main(argv=None):
    parser = argparse.ArgumentParser(prog="charge_midnight")
    parser.add_argument("--db", default=os.environ.get("SERVICE_DB", "var/desk.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="run the example in a temporary database")
    run = commands.add_parser("run", help="run a business operation against the selected database")
    run.add_argument("operation")
    run.add_argument("payload", nargs="?", default="-")
    bench = commands.add_parser("bench", help="measure the processing path")
    bench.add_argument("--size", type=int, default=1000)
    bench.add_argument("--rounds", type=int, default=7)
    fuzz = commands.add_parser("fuzz", help="replay seeded variation")
    fuzz.add_argument("--seed", type=int, default=31)
    fuzz.add_argument("--rounds", type=int, default=20)
    serve = commands.add_parser("serve", help="serve operations over HTTP")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    try:
        if args.command == "serve":
            with make_server(args.host, args.port, Desk(args.db)) as server:
                server.serve_forever()
            return 0
        if args.command == "demo":
            with TemporaryDirectory() as directory:
                result = demo(Desk(Path(directory) / "sample.sqlite3"))
        elif args.command == "run":
            document = sys.stdin.read() if args.payload == "-" else Path(args.payload).read_text(encoding="utf-8")
            result = Desk(args.db).operate(args.operation, json.loads(document))
        elif args.command == "bench":
            result = benchmark(args.size, args.rounds)
        else:
            result = replay(args.seed, args.rounds)
    except (ValueError, KeyError, OSError, TypeError) as error:
        print(json.dumps({"error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
