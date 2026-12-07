"""Trusted local commands; serve never implicitly initializes or seeds the DB."""

import argparse
from pathlib import Path
import sqlite3

from .config import Settings
from .db import Database
from .seed import seed_demo


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, default=Settings.from_env().db_path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Initialize/migrate the DB without deleting existing records")
    seed = commands.add_parser("seed-demo", help="Seed only an empty initialized DB")
    seed.add_argument("--manifest", type=Path, required=True)
    commands.add_parser("serve", help="Serve 127.0.0.1:8000 with one worker and no proxy-header trust")
    args = parser.parse_args()
    db = Database(args.db_path)
    try:
        if args.command == "init-db":
            db.initialize()
            db.validate()
            print("DB schema ready (version 1); existing records preserved.")
        elif args.command == "seed-demo":
            print(f"Seeded three demo accounts and {seed_demo(db, args.manifest)} transactions.")
        else:
            from .app import create_app
            import uvicorn
            db.validate()
            uvicorn.run(create_app(args.db_path), host="127.0.0.1", port=8000, workers=1, proxy_headers=False)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Command failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
