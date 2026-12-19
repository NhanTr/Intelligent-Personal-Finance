"""Run the guided bank UI on a SQLite backup, preserving the original live data.

Credentials are read from a local key file/environment, never passed on the command
line as values. Reuse a prepared database explicitly; never overwrite an existing copy.
"""
from argparse import ArgumentParser
import os
from pathlib import Path
import socket
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--source-db', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--key-file', type=Path, required=True)
    parser.add_argument('--web-dir', type=Path, default=ROOT / 'mobile/build/web')
    parser.add_argument('--port', type=int, default=8509)
    parser.add_argument('--reuse', action='store_true')
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    source, target = args.source_db.resolve(), args.database.resolve()
    if source == target or not source.is_file():
        parser.error('Source must exist and the preview must use a separate database.')
    if not (args.web_dir / 'index.html').is_file():
        parser.error('Build Flutter Web before starting the preview.')
    from cryptography.fernet import Fernet
    from finance_api.db import Database
    key = args.key_file.read_text(encoding='utf-8').strip()
    cipher = Fernet(key.encode())
    if target.exists() and not args.reuse:
        parser.error('Preview database already exists. Use --reuse to preserve it.')
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as old:
            with sqlite3.connect(target) as new:
                old.backup(new)
    db = Database(target)
    db.initialize()
    db.validate()
    with db.connect() as conn:
        if conn.execute('SELECT 1 FROM users WHERE demo_dataset_id IS NOT NULL').fetchone():
            parser.error('A personal database is required; seeded sample data is not allowed.')
        for row in conn.execute('SELECT environment,token_cipher FROM sepay_connections'):
            if row['environment'] != 'live':
                parser.error('Preview requires a live database.')
            if row['token_cipher']:
                cipher.decrypt(row['token_cipher'].encode())
        counts = {table: conn.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]
                  for table in ('users', 'wallets', 'transactions')}
    print(f'Prepared personal preview: {counts}', flush=True)
    if args.prepare_only:
        return
    with socket.socket() as probe:
        try:
            probe.bind(('127.0.0.1', args.port))
        except OSError:
            parser.error('Preview port is in use; existing services were not stopped.')
    os.environ['FINANCE_SEPAY_KEY'] = key
    os.environ['FINANCE_SEPAY_ENV'] = 'live'
    os.environ['FINANCE_DB_PATH'] = str(target)
    os.environ['FINANCE_APP_ORIGIN'] = f'http://localhost:{args.port}'
    from finance_api.app import create_app
    from fastapi.staticfiles import StaticFiles
    import uvicorn
    app = create_app(target)
    app.mount('/', StaticFiles(directory=args.web_dir.resolve(), html=True))
    print(f'So May: http://localhost:{args.port} (SePay live; source database unchanged)', flush=True)
    uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False, log_level='warning')


if __name__ == '__main__':
    main()
