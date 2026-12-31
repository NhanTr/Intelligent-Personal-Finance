"""Trusted local commands; serve never implicitly initializes or seeds the DB."""

import argparse
from pathlib import Path
import sqlite3
import getpass
import re
from datetime import datetime, timezone

from .config import Settings
from .db import Database, SCHEMA_VERSION
from .models import ID_PATTERN
from .security import hash_password
from .seed import seed_demo, seed_qa_accounts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", type=Path, default=Settings.from_env().db_path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db", help="Initialize/migrate the DB without deleting existing records")
    user = commands.add_parser("create-user", help="Create a personal user; prompts for password without echo")
    user.add_argument("user_id")
    webhook = commands.add_parser("serve-webhooks", help="Expose only SePay webhook routes on loopback for a tunnel")
    webhook.add_argument("--port", type=int, default=8001)
    seed = commands.add_parser("seed-demo", help="Seed only an empty initialized DB")
    seed.add_argument("--manifest", type=Path, required=True)
    commands.add_parser("seed-qa-accounts", help="Create/reset qa_a and qa_b with fixed local demo credentials; preserve financial data")
    serve = commands.add_parser("serve", help="Serve 127.0.0.1:8000 with one worker and no proxy-header trust")
    serve.add_argument("--port", type=int, default=8000, metavar="PORT")
    serve.add_argument("--web-dir", type=Path, help="Serve a built Flutter web client at the same origin")
    args = parser.parse_args()
    db = Database(args.db_path)
    try:
        if args.command == "init-db":
            db.initialize()
            db.validate()
            print(f"DB schema ready (version {SCHEMA_VERSION}); existing records preserved.")
        elif args.command == "seed-demo":
            print(f"Seeded three demo accounts and {seed_demo(db, args.manifest)} transactions.")
        elif args.command == "seed-qa-accounts":
            result = seed_qa_accounts(db)
            print(f"QA accounts ready in {db.path.resolve()}")
            for action, users in result.items():
                print(f"{action}: {', '.join(users) or '-'}")
        elif args.command == "create-user":
            db.validate()
            if len(args.user_id) > 128 or not re.fullmatch(ID_PATTERN, args.user_id):
                raise ValueError("Invalid user ID")
            password = getpass.getpass("Password (at least 12 characters): ")
            confirm = getpass.getpass("Confirm password: ")
            if len(password) < 12 or len(password) > 256 or password != confirm:
                raise ValueError("Passwords must match and contain 12-256 characters")
            with db.connect() as conn, conn:
                if conn.execute("SELECT 1 FROM users WHERE demo_dataset_id IS NOT NULL LIMIT 1").fetchone():
                    raise ValueError("Use a separate database for personal accounts")
                conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES (?,?,?)",
                             (args.user_id, hash_password(password), datetime.now(timezone.utc).isoformat()))
            print(f"Created personal account: {args.user_id}")
        else:
            from .app import create_app
            import uvicorn
            if not 1 <= args.port <= 65535:
                raise ValueError("--port must be between 1 and 65535")
            db.validate()
            if args.command == "serve-webhooks":
                from .webhook_gateway import create_gateway
                app = create_gateway(args.db_path)
            else:
                app = create_app(args.db_path)
            if args.command == "serve" and args.web_dir is not None:
                from fastapi.staticfiles import StaticFiles

                if not (args.web_dir / "index.html").is_file():
                    raise ValueError("--web-dir must contain the Flutter web build. Run flutter build web first.")
                app.mount("/", StaticFiles(directory=args.web_dir, html=True), name="flutter-web")
            uvicorn.run(app, host="127.0.0.1", port=args.port, workers=1, proxy_headers=False, access_log=False)
    except (OSError, ValueError, sqlite3.Error) as exc:
        parser.exit(1, f"Command failed: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
