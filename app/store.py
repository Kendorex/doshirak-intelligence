import json
import secrets
import sqlite3

from .bank import Statement, parse_statement
from .config import DATABASE_PATH, STATEMENT_PATH


def connect():
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=15)
    connection.execute('CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, data TEXT NOT NULL)')
    return connection


def load(session_id: str | None):
    with connect() as db:
        row = db.execute('SELECT data FROM sessions WHERE id = ?', (session_id or '',)).fetchone()
        if row:
            data = json.loads(row[0])
            if data.get('answer_version') != 2:
                # Preserve earlier dialogs locally without repeating unverified amounts.
                data['archived_history'] = data.get('archived_history', []) + data.get('history', [])
                data.update(history=[], menu=None, answer_version=2)
                db.execute('UPDATE sessions SET data = ? WHERE id = ?', (json.dumps(data,ensure_ascii=False),session_id))
            return session_id, data, False
        statement = parse_statement(STATEMENT_PATH.read_bytes(), STATEMENT_PATH.name) if STATEMENT_PATH.is_file() else None
        data = {'balance': None, 'scholarship': 1_000_000, 'address': '', 'reserve': 0,
                'statement': statement.to_dict() if statement else None, 'history': [], 'menu': None, 'answer_version':2}
        session_id = secrets.token_urlsafe(32)
        db.execute('INSERT INTO sessions VALUES (?, ?)', (session_id, json.dumps(data, ensure_ascii=False)))
        return session_id, data, True


def save(session_id: str, data: dict):
    with connect() as db:
        db.execute('UPDATE sessions SET data = ? WHERE id = ?', (json.dumps(data, ensure_ascii=False), session_id))


def get_statement(data: dict) -> Statement | None:
    return Statement.from_dict(data['statement']) if data['statement'] else None
