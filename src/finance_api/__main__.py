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
    serve = commands.add_parser("serve", help="Serve 127.0.0.1:8000 with one worker and no proxy-header trust")
    serve.add_argument("--port", type=int, default=8000, metavar="PORT")
    serve.add_argument("--web-dir", type=Path, help="Serve a built Flutter web client at the same origin")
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
            if not 1 <= args.port <= 65535:
                raise ValueError("--port must be between 1 and 65535")
            db.validate()
            app = create_app(args.db_path)
            if args.web_dir is not None:
                from fastapi.staticfiles import StaticFiles

                if not (args.web_dir / "index.html").is_file():
                    raise ValueError("--web-dir must contain the Flutter web build. Run flutter build web first.")
                app.mount("/", StaticFiles(directory=args.web_dir, html=True), name="flutter-web")
            uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1, proxy_headers=False)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Command failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
